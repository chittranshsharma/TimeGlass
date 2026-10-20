"""Leased worker: bounded child execution, checkpoint recovery and optional AI."""

import asyncio
import logging
import math
import os
from typing import Any, Literal

from timeglass.ai import PROMPT_VERSION, AIRateLimited, AISettings, AIUnavailable, Explainer
from timeglass.database import LeaseLost, Repository
from timeglass.execution import ExecutionCancelled, ExecutionFailed, execute, reclaim_job_containers
from timeglass.export import export_pytest
from timeglass.minimize import minimize
from timeglass.models import Capsule, ReplayResult, digest
from timeglass.storage import ArtifactStore
from timeglass.verification import verify_export

logger = logging.getLogger(__name__)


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

        async def runner(candidate: Capsule) -> ReplayResult:
            if await control():
                raise ExecutionCancelled()
            return await execute(
                candidate,
                mode=mode,
                control=control,
                owner=(job_id, token),
                fixture_database_url=os.environ.get("TIMEGLASS_FIXTURE_DATABASE_URL")
                if mode == "native"
                else None,
            )

        if claim["kind"] == "replay":
            result = (
                await execute(
                    capsule,
                    fixed=bool(config.get("fixed", False)),
                    mode=mode,
                    control=control,
                    owner=(job_id, token),
                    fixture_database_url=os.environ.get("TIMEGLASS_FIXTURE_DATABASE_URL")
                    if mode == "native"
                    else None,
                )
            ).model_dump()
        elif claim["kind"] == "minimize":
            result = (
                await minimize(
                    capsule,
                    budget=int(config.get("budget", 100)),
                    runner=runner,
                    checkpoint=claim.get("checkpoint"),
                    on_checkpoint=checkpoint,
                    simplify_payloads=bool(config.get("simplify_payloads", True)),
                    context=digest(
                        {
                            "mode": mode,
                            "image": os.environ.get("TIMEGLASS_RUNNER_IMAGE", "timeglass-runner:0.1.0"),
                            "fixture_database": bool(os.environ.get("TIMEGLASS_FIXTURE_DATABASE_URL")),
                        }
                    ),
                )
            ).model_dump()
            result["execution"] = mode
        elif claim["kind"] == "verify_export":
            if source_job := config.get("source_job"):
                source = repo.job(str(source_job))
                if source["capsule_id"] != capsule.id or source["state"] != "succeeded" or source["kind"] != "minimize" or source["result"]["reason"] in {"unstable_baseline", "validation_failed"}:
                    raise ExecutionFailed("a confirmed shorter recording is required")
                capsule = Capsule.model_validate(source["result"]["capsule"])
                capsule.id = digest({"job": source_job, "reduced": True})[:32]
            bundle = export_pytest(capsule)
            result = await verify_export(capsule, control, bundle=bundle)
            result["export_checksum"] = store.put_bytes(bundle)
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
