"""Leased worker: bounded child execution, checkpoint recovery and optional AI."""

import asyncio
import logging
import math
import os
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any, Literal

from filelock import FileLock, Timeout

from timeglass.ai import PROMPT_VERSION, AIRateLimited, AISettings, AIUnavailable, Explainer
from timeglass.database import LeaseLost, Repository, sqlite_path
from timeglass.execution import (
    ExecutionCancelled,
    ExecutionFailed,
    execute,
    reclaim_job_containers,
    runner_image,
)
from timeglass.export import export_pytest
from timeglass.minimize import StaleCheckpoint, minimize
from timeglass.models import UNCONFIRMED, Capsule, ReplayResult, digest
from timeglass.storage import ArtifactStore
from timeglass.verification import verify_export

logger = logging.getLogger(__name__)


@contextmanager
def worker_lock(url: str) -> Iterator[None]:
    """SQLite supports one worker. PostgreSQL coordinates any number itself."""
    path = sqlite_path(url)
    if path is None:
        yield
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    lock = FileLock(f"{path}.worker.lock", timeout=0)
    try:
        lock.acquire()
    except Timeout:
        raise ValueError(f"Timeglass is already running with {path}") from None
    try:
        yield
    finally:
        lock.release()


def confirmed_reduction(repo: Repository, job_id: str, capsule_id: str) -> Capsule:
    """The shortened steps of a usable reduction of this recording."""
    source = repo.job(job_id)
    if (
        source["capsule_id"] != capsule_id
        or source["kind"] != "minimize"
        or source["state"] != "succeeded"
        or source["result"]["reason"] in UNCONFIRMED
    ):
        raise ExecutionFailed("a confirmed shorter recording is required")
    capsule = Capsule.model_validate(source["result"]["capsule"])
    capsule.id = digest({"job": job_id, "reduced": True})[:32]
    return capsule


async def run_one(repo: Repository, store: ArtifactStore) -> bool:
    claim = repo.claim()
    if claim is None:
        return False
    job_id, token = claim["id"], claim["lease_token"]

    async def control() -> bool:
        return repo.heartbeat(job_id, token)

    async def checkpoint(data: dict[str, Any]) -> None:
        if await control():
            raise ExecutionCancelled()
        repo.save_checkpoint(job_id, token, data)

    try:
        capsule = store.get(repo.checksum(claim["capsule_id"]))
        config = claim["config"]
        mode: Literal["native", "docker"] = "docker" if config.get("execution") == "docker" else "native"
        if mode == "docker":
            await reclaim_job_containers(job_id, token)

        async def runner(candidate: Capsule, *, fixed: bool = False) -> ReplayResult:
            if await control():
                raise ExecutionCancelled()
            return await execute(
                candidate,
                fixed=fixed,
                mode=mode,
                control=control,
                owner=(job_id, token),
                fixture_database_url=os.environ.get("TIMEGLASS_FIXTURE_DATABASE_URL")
                if mode == "native"
                else None,
            )

        if claim["kind"] == "replay":
            result = (await runner(capsule, fixed=bool(config.get("fixed", False)))).model_dump()
        elif claim["kind"] == "minimize":

            async def shorten(saved: dict[str, Any] | None) -> dict[str, Any]:
                reduction = await minimize(
                    capsule,
                    budget=int(config.get("budget", 100)),
                    runner=runner,
                    checkpoint=saved,
                    on_checkpoint=checkpoint,
                    simplify_payloads=bool(config.get("simplify_payloads", True)),
                    context=digest(
                        {
                            "mode": mode,
                            "image": runner_image(),
                            "fixture_database": bool(os.environ.get("TIMEGLASS_FIXTURE_DATABASE_URL")),
                        }
                    ),
                )
                return reduction.model_dump()

            try:
                result = await shorten(claim.get("checkpoint"))
            except StaleCheckpoint:
                # For example, the search was interrupted before an upgrade changed the runner image.
                logger.warning("saved progress for job %s no longer applies; starting its search again", job_id)
                result = await shorten(None)
            result["execution"] = mode
        elif claim["kind"] == "compare":
            source_job = str(config["source_job"])
            shorter = confirmed_reduction(repo, source_job, capsule.id)
            broken = await runner(shorter)
            await checkpoint({"stage": "fixed_version"})
            result = {
                "source_job": source_job,
                "broken": broken.model_dump(),
                "fixed": (await runner(shorter, fixed=True)).model_dump(),
                "execution": mode,
            }
        elif claim["kind"] == "verify_export":
            source_job = config.get("source_job")
            if source_job:
                capsule = confirmed_reduction(repo, str(source_job), capsule.id)
            bundle = export_pytest(capsule)
            result = await verify_export(capsule, control, bundle=bundle)
            result["export_checksum"] = store.put_bytes(bundle)
            result["source_job"] = source_job
        elif claim["kind"] == "explain":
            settings = AISettings.model_validate(config)
            cache_key = digest(
                {
                    "evidence": repo.checksum(capsule.id),
                    "settings": settings.model_dump(),
                    "prompt": PROMPT_VERSION,
                }
            )
            report = repo.cached_report(cache_key)
            cached = report is not None
            if report is None:
                explainer = Explainer(settings)
                for attempt in range(3):
                    if await control():
                        raise ExecutionCancelled()
                    try:
                        report = (await explainer.explain(capsule)).model_dump()
                        break
                    except AIRateLimited as exc:
                        if attempt == 2 or not exc.retryable:
                            raise
                        await checkpoint({"stage": "rate_limit_wait", "attempts": attempt + 1})
                        for _ in range(math.ceil(exc.retry_after)):
                            if await control():
                                raise ExecutionCancelled() from None
                            await asyncio.sleep(1)
                assert report is not None
                repo.save_report(cache_key, capsule.id, settings.provider, settings.model, report)
            result = {
                "report": report,
                "provider": settings.provider,
                "model": settings.model,
                "cached": cached,
            }
        else:
            raise ValueError("unknown job kind")
        repo.finish(job_id, token, result=result)
    except asyncio.CancelledError:
        # The worker is being stopped on purpose, which must not use up one of the job's attempts.
        repo.release(job_id, token)
        raise
    except ExecutionCancelled:
        repo.finish(job_id, token)
    except LeaseLost:
        logger.warning("lease lost for job %s; result not published", job_id)
    except Exception as exc:
        message = (
            str(exc)
            if isinstance(exc, (ExecutionFailed, AIUnavailable))
            else f"job failed: {type(exc).__name__}"
        )
        try:
            repo.finish(job_id, token, error=message[:500])
        except LeaseLost:
            logger.warning("lease lost while recording failure %s", job_id)
    return True


async def run_forever(repo: Repository, store: ArtifactStore) -> None:
    while True:
        try:
            if not await run_one(repo, store):
                await asyncio.sleep(0.5)
        except Exception:
            logger.error("worker could not claim work; retrying database connection")
            await asyncio.sleep(2)
