"""Explicit live Docker worker-kill gate against a disposable *_test database."""

from __future__ import annotations

import asyncio
import multiprocessing
import os
import subprocess
import tempfile
import time
from datetime import timedelta
from pathlib import Path

from sqlalchemy import delete
from sqlalchemy.orm import Session

from timeglass.database import CapsuleRecord, Job, Repository, now
from timeglass.demo import capture_demo
from timeglass.execution import docker_path, workspace_scope
from timeglass.storage import ArtifactStore
from timeglass.worker import run_one


def worker_once(url: str, artifacts: str) -> None:
    repo = Repository(url)
    try:
        asyncio.run(run_one(repo, ArtifactStore(Path(artifacts))))
    finally:
        repo.engine.dispose()


def owned_containers(docker: str, job_id: str) -> list[str]:
    command = [docker, "ps", "-aq", "--filter", f"label=timeglass.workspace={workspace_scope()}", "--filter", f"label=timeglass.job={job_id}"]
    result = subprocess.run(command, capture_output=True, text=True, timeout=10, check=True)
    return result.stdout.splitlines()


async def main() -> None:
    url = os.environ.get("TIMEGLASS_TEST_DATABASE_URL", "")
    if not url.rsplit("/", 1)[-1].endswith("_test"):
        raise RuntimeError("Set TIMEGLASS_TEST_DATABASE_URL to a migrated disposable *_test database")
    docker = docker_path()
    if not docker:
        raise RuntimeError("Docker CLI is unavailable")
    repo = Repository(url)
    with Session(repo.engine) as session, session.begin():
        session.execute(delete(Job))
        session.execute(delete(CapsuleRecord))
    with tempfile.TemporaryDirectory(prefix="timeglass-crash-") as artifacts:
        store = ArtifactStore(Path(artifacts))
        capsule = await capture_demo()
        repo.save_capsule(capsule, store.put(capsule))
        job_id = repo.enqueue(capsule.id, "minimize", {"budget": 100, "execution": "docker", "simplify_payloads": True})
        process = multiprocessing.get_context("spawn").Process(target=worker_once, args=(url, artifacts))
        process.start()
        try:
            deadline = time.monotonic() + 90
            while time.monotonic() < deadline:
                job = repo.job(job_id)
                with Session(repo.engine) as session:
                    row = session.get(Job, job_id)
                    attempts = int((row.checkpoint or {}).get("attempts", 0)) if row else 0
                if attempts >= 3 and process.is_alive():
                    break
                if not process.is_alive():
                    raise AssertionError("worker finished before the kill point")
                await asyncio.sleep(0.1)
            else:
                raise AssertionError("worker did not make three checkpointed Docker attempts")

            process.terminate()
            process.join(timeout=10)
            if process.is_alive():
                raise AssertionError("owned worker did not terminate")
            assert job["state"] == "running"
            checkpointed = attempts
            with Session(repo.engine) as session, session.begin():
                row = session.get(Job, job_id)
                assert row is not None
                row.lease_until = now() - timedelta(seconds=1)
            assert await run_one(repo, store)
            recovered = repo.job(job_id)
            assert recovered["state"] == "succeeded", recovered
            assert recovered["attempts"] == 2
            assert recovered["result"]["reduced_actions"] == 3
            assert recovered["result"]["attempts"] >= checkpointed
            assert not owned_containers(docker, job_id)
            print(f"Killed worker after {checkpointed} checkpointed Docker checks; reclaimed lease and finished in two ownership attempts with no owned containers")
        finally:
            if process.is_alive():
                process.terminate()
                process.join(timeout=10)
    repo.engine.dispose()


if __name__ == "__main__":
    multiprocessing.freeze_support()
    asyncio.run(main())
