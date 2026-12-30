import asyncio
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from timeglass import api, worker
from timeglass.api import create_app
from timeglass.database import Repository
from timeglass.demo import capture_demo
from timeglass.execution import docker_command, runner_image
from timeglass.minimize import minimize
from timeglass.models import Capsule, ReplayResult
from timeglass.replay import replay
from timeglass.storage import ArtifactStore
from timeglass.worker import run_one


async def test_reduction_keeps_its_check_history_without_changing_the_result() -> None:
    source = await capture_demo()
    result = await minimize(source)
    assert (result.reduced_actions, result.attempts) == (3, 13)
    assert [check.number for check in result.trail] == list(range(1, 14))
    assert [check.outcome for check in result.trail] == result.checks
    shrinks = [check.number for check in result.trail if check.stage == "requests" and check.outcome == "same_failure"]
    assert shrinks == [4, 7]
    assert result.trail[0].steps == [(0, 7)]
    assert result.trail[4].steps == [(6, 7)]
    assert result.trail[-1].steps == [(5, 7)]
    assert (result.trail[0].bytes, result.trail[-1].bytes) == (result.original_bytes, result.reduced_bytes)
    assert all(check.ms > 0 for check in result.trail)


async def test_check_history_survives_an_interruption() -> None:
    source = await capture_demo()
    saved: dict[str, object] = {}
    calls = 0

    async def checkpoint(value: dict[str, object]) -> None:
        saved.clear()
        saved.update(json.loads(json.dumps(value)))

    async def interrupted(capsule: Capsule) -> ReplayResult:
        nonlocal calls
        calls += 1
        if calls == 6:
            raise RuntimeError("killed")
        return await replay(capsule)

    with pytest.raises(RuntimeError):
        await minimize(source, runner=interrupted, on_checkpoint=checkpoint)
    result = await minimize(source, checkpoint=saved)
    assert result.reduced_actions == 3
    # Check 6 was started but never finished, so its number is honestly absent.
    assert [check.number for check in result.trail] == [1, 2, 3, 4, 5, *range(7, 15)]


async def test_replay_reports_which_saved_replies_each_step_used() -> None:
    capsule = await capture_demo()
    ids = {dependency.scope: dependency.id for dependency in capsule.dependencies}
    assert (await replay(capsule)).used == {"first": [ids["first"]], "duplicate": [ids["duplicate"]]}
    assert (await replay(capsule, fixed=True)).used == {"first": [ids["first"]]}


@pytest.fixture
def in_process(monkeypatch: pytest.MonkeyPatch) -> None:
    """Skip child start-up. Real subprocess execution is covered by the worker tests."""

    async def execute(capsule: Capsule, *, fixed: bool = False, **_: object) -> ReplayResult:
        return await replay(capsule, fixed=fixed)

    monkeypatch.setattr(worker, "execute", execute)


async def test_comparison_and_proof_belong_to_the_latest_reduction(
    repo: Repository, tmp_path: Path, in_process: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = ArtifactStore(tmp_path / "artifacts")
    with TestClient(create_app(repo, store)) as client:
        capsule_id = client.post("/api/v1/demo/capture").json()["id"]
        base = f"/api/v1/capsules/{capsule_id}"

        async def run(path: str, body: dict[str, object]) -> dict[str, object]:
            response = client.post(f"{base}/{path}", json=body)
            assert response.status_code == 202, response.text
            assert await run_one(repo, store)
            job: dict[str, object] = client.get(f"/api/v1/jobs/{response.json()['job_id']}").json()
            assert job["state"] == "succeeded", job["error"]
            return job

        def summary() -> tuple[object, object]:
            row = next(item for item in client.get("/api/v1/capsules").json() if item["id"] == capsule_id)
            return row["reduced_actions"], row["proven"]

        assert summary() == (None, False)
        replayed = await run("replays", {})
        assert client.post(f"{base}/comparisons", json={"source_job": replayed["id"]}).status_code == 409
        unconfirmed = await run("minimizations", {"budget": 6, "simplify_payloads": False})
        reduction = await run("minimizations", {})
        assert summary() == (3, False)
        compared = await run("comparisons", {"source_job": reduction["id"]})
        result = compared["result"]
        assert isinstance(result, dict)
        assert (result["broken"]["outcome"], result["fixed"]["outcome"]) == ("same_failure", "passed")
        assert result["source_job"] == reduction["id"] != unconfirmed["id"]
        assert set(result["broken"]["responses"]) == {"first", "duplicate", "audit"}
        assert summary() == (3, False)
        exported = await run("export-checks", {"source_job": reduction["id"]})
        assert isinstance(exported["result"], dict) and exported["result"]["source_job"] == reduction["id"]
        assert summary() == (3, True)
        real = worker.execute

        async def broken_fix(capsule: Capsule, **_: object) -> ReplayResult:
            return await replay(capsule)

        monkeypatch.setattr(worker, "execute", broken_fix)
        await run("comparisons", {"source_job": reduction["id"]})
        assert summary() == (3, False), "the latest comparison decides"
        monkeypatch.setattr(worker, "execute", real)
        for _ in range(31):
            repo.cancel(repo.enqueue(capsule_id, "replay", {}))
        listed = client.get(f"{base}/jobs").json()
        assert reduction["id"] in [job["id"] for job in listed], "newer checks must not hide the result"
        assert listed == sorted(listed, key=lambda job: job["created_at"], reverse=True)
        await run("minimizations", {"budget": 90})
        assert summary() == (3, False)


async def test_progress_saved_before_an_upgrade_restarts_the_search(
    repo: Repository, tmp_path: Path, in_process: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = ArtifactStore(tmp_path / "artifacts")
    capsule = await capture_demo()
    repo.save_capsule(capsule, store.put(capsule))
    job_id = repo.enqueue(capsule.id, "minimize", {})
    calls = 0

    async def stopped(capsule: Capsule, *, fixed: bool = False, **_: object) -> ReplayResult:
        nonlocal calls
        calls += 1
        if calls == 5:
            raise asyncio.CancelledError
        return await replay(capsule, fixed=fixed)

    with monkeypatch.context() as patch:
        patch.setattr(worker, "execute", stopped)
        patch.setenv("TIMEGLASS_RUNNER_IMAGE", "timeglass-runner:0.1.0")
        with pytest.raises(asyncio.CancelledError):
            await run_one(repo, store)
    assert repo.job(job_id)["state"] == "queued"
    assert await run_one(repo, store)
    job = repo.job(job_id)
    assert job["state"] == "succeeded", job["error"]
    assert job["result"]["trail"][0]["number"] == 1 and job["result"]["reduced_actions"] == 3


async def test_docker_without_the_runner_image_is_refused(
    repo: Repository, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def yes() -> bool:
        return True

    async def no() -> bool:
        return False

    monkeypatch.setattr(api, "docker_ready", yes)
    monkeypatch.setattr(api, "runner_ready", no)
    with TestClient(create_app(repo, ArtifactStore(tmp_path / "artifacts"))) as client:
        capsule_id = client.post("/api/v1/demo/capture").json()["id"]
        response = client.post(f"/api/v1/capsules/{capsule_id}/replays", json={"execution": "docker"})
        assert response.status_code == 409 and "image" in response.json()["detail"]
        status = client.get("/api/v1/status").json()
        assert status["docker_ready"] and not status["runner_ready"]
        assert status["database_kind"] == repo.dialect
    command = docker_command("docker", "tg-run-test", runner_image())
    assert command[command.index("--pull") + 1] == "never"
