import os
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, update
from sqlalchemy.orm import Session

from timeglass.api import create_app
from timeglass.database import CapsuleRecord, Job, LeaseLost, Repository, now
from timeglass.demo import capture_demo
from timeglass.minimize import minimize
from timeglass.models import Predicate
from timeglass.replay import replay
from timeglass.storage import ArtifactStore
from timeglass.worker import run_one

pytestmark = pytest.mark.postgres


@pytest.fixture
def repo():  # type: ignore[no-untyped-def]
    url = os.environ.get("TIMEGLASS_TEST_DATABASE_URL")
    if not url:
        pytest.skip("set TIMEGLASS_TEST_DATABASE_URL to a migrated disposable PostgreSQL database")
    if not url.rsplit("/", 1)[-1].endswith("_test"):
        pytest.fail("integration tests require a database name ending in _test")
    repository = Repository(url)
    with Session(repository.engine) as session, session.begin():
        session.execute(delete(Job))
        session.execute(delete(CapsuleRecord))
    yield repository
    repository.engine.dispose()


async def seed(repo: Repository, store: ArtifactStore) -> str:
    capsule = await capture_demo()
    repo.save_capsule(capsule, store.put(capsule))
    return capsule.id


async def test_real_postgres_worker_replay_and_minimize(repo: Repository, tmp_path: Path) -> None:
    store = ArtifactStore(tmp_path)
    capsule_id = await seed(repo, store)
    job_id = repo.enqueue(capsule_id, "replay", {})
    assert await run_one(repo, store)
    assert repo.job(job_id)["state"] == "succeeded"
    assert repo.job(job_id)["result"]["outcome"] == "same_failure"
    reduction_id = repo.enqueue(capsule_id, "minimize", {"budget": 100})
    await run_one(repo, store)
    assert repo.job(reduction_id)["result"]["reduced_actions"] == 3
    assert not await run_one(repo, store)


async def test_real_postgres_fixture_is_reset_for_each_replay(repo: Repository) -> None:
    capsule = await capture_demo()
    url = os.environ["TIMEGLASS_TEST_DATABASE_URL"]

    async def runner(candidate):  # type: ignore[no-untyped-def]
        return await replay(candidate, fixture_database_url=url)

    for _ in range(3):
        assert (await runner(capsule)).outcome == "same_failure"
    reduced = await minimize(capsule, runner=runner)
    assert reduced.reduced_actions == 3
    assert (await replay(reduced.capsule, fixed=True, fixture_database_url=url)).outcome == "passed"
    from sqlalchemy import text

    with repo.engine.connect() as connection:
        assert (
            connection.scalar(
                text("SELECT count(*) FROM information_schema.schemata WHERE schema_name LIKE 'tg_run_%'")
            )
            == 0
        )


async def test_named_state_assertion_reads_fresh_postgres_fixture(repo: Repository) -> None:
    capsule = await capture_demo()
    capsule.predicate = Predicate(
        kind="fixture", action_id="audit", status=200,
        field="duplicate_order_count", equals=1, healthy_equals=0,
    )
    url = os.environ["TIMEGLASS_TEST_DATABASE_URL"]
    for _ in range(2):
        assert (await replay(capsule, fixture_database_url=url)).outcome == "same_failure"
    assert (await replay(capsule, fixed=True, fixture_database_url=url)).outcome == "passed"


async def test_concurrent_claim_and_stale_worker_fencing(repo: Repository, tmp_path: Path) -> None:
    capsule_id = await seed(repo, ArtifactStore(tmp_path))
    job_id = repo.enqueue(capsule_id, "replay", {})
    with ThreadPoolExecutor(max_workers=4) as executor:
        claims = list(executor.map(lambda _: repo.claim(), range(4)))
    owned = [claim for claim in claims if claim is not None]
    assert len(owned) == 1
    token = owned[0]["lease_token"]
    with Session(repo.engine) as session, session.begin():
        session.execute(update(Job).where(Job.id == job_id).values(lease_until=now() - timedelta(seconds=1)))
    recovered = repo.claim()
    assert recovered is not None and recovered["lease_token"] != token
    with pytest.raises(LeaseLost):
        repo.finish(job_id, token, result={"wrong_owner": True})
    repo.finish(job_id, recovered["lease_token"], result={"recovered": True})
    assert repo.job(job_id)["attempts"] == 2


async def test_cancellation_queued_and_running(repo: Repository, tmp_path: Path) -> None:
    capsule_id = await seed(repo, ArtifactStore(tmp_path))
    queued = repo.enqueue(capsule_id, "replay", {})
    repo.cancel(queued)
    assert repo.job(queued)["state"] == "cancelled"
    assert repo.claim() is None
    running = repo.enqueue(capsule_id, "replay", {})
    owned = repo.claim()
    assert owned is not None
    repo.cancel(running)
    assert repo.heartbeat(running, owned["lease_token"])
    repo.finish(running, owned["lease_token"], result={"discard": True})
    assert repo.job(running)["state"] == "cancelled"
    assert repo.job(running)["result"] is None


async def test_api_capture_job_export_and_boundaries(repo: Repository, tmp_path: Path) -> None:
    store = ArtifactStore(tmp_path)
    with TestClient(create_app(repo, store)) as client:
        assert client.get("/health").status_code == 200
        assert client.get("/ready").json() == {"database": True}
        captured = client.post("/api/v1/demo/capture")
        assert captured.status_code == 201
        capsule_id = captured.json()["id"]
        assert len(client.get("/api/v1/capsules").json()) == 1
        assert len(client.get(f"/api/v1/capsules/{capsule_id}").json()["actions"]) == 8
        scheduled = client.post(f"/api/v1/capsules/{capsule_id}/replays", json={})
        assert scheduled.status_code == 202
        await run_one(repo, store)
        assert (
            client.get(f"/api/v1/jobs/{scheduled.json()['job_id']}").json()["result"]["outcome"]
            == "same_failure"
        )
        exported = client.get(f"/api/v1/capsules/{capsule_id}/export")
        assert exported.status_code == 200 and exported.content.startswith(b"PK")
        assert client.get("/api/v1/jobs/missing").status_code == 404
        assert (
            client.post(f"/api/v1/capsules/{capsule_id}/minimizations", json={"budget": 2}).status_code == 422
        )
        assert client.get("/health", headers={"origin": "https://attacker.example"}).status_code == 403
        assert client.get("/health", headers={"host": "attacker.example"}).status_code == 403


async def test_capture_session_ingestion_is_redacted_idempotent_and_finalizable(
    repo: Repository, tmp_path: Path
) -> None:
    capsule = await capture_demo()
    with TestClient(create_app(repo, ArtifactStore(tmp_path))) as client:
        response = client.post(
            "/api/v1/captures",
            json={"project": "session-test", "revision": "v1", "policy": {"secret_fields": ["campaign"]}},
        )
        capture_id = response.json()["id"]
        batch = {
            "ingestion_id": "batch-one",
            "actions": [action.model_dump() for action in capsule.actions],
            "dependencies": [item.model_dump() for item in capsule.dependencies],
            "controlled_values": [item.model_dump() for item in capsule.controlled_values],
        }
        assert client.post(f"/api/v1/captures/{capture_id}/events", json=batch).status_code == 202
        assert client.post(f"/api/v1/captures/{capture_id}/events", json=batch).status_code == 202
        assert len(repo.capture(capture_id)["data"]["actions"]) == 8
        assert (
            repo.capture(capture_id)["data"]["actions"][5]["request"]["body"]["metadata"]["campaign"]
            == "[REDACTED]"
        )
        response = client.post(
            f"/api/v1/captures/{capture_id}/complete",
            json={"predicate": capsule.predicate.model_dump(), "controls_enabled": True},
        )
        assert response.status_code == 201, response.text
        assert client.get(f"/api/v1/capsules/{capture_id}").json()["controls_enabled"] is True
        assert client.post(f"/api/v1/captures/{capture_id}/events", json=batch).status_code == 422


async def test_completed_job_sse_and_reduced_export(repo: Repository, tmp_path: Path) -> None:
    store = ArtifactStore(tmp_path)
    capsule_id = await seed(repo, store)
    job_id = repo.enqueue(capsule_id, "minimize", {"budget": 100})
    await run_one(repo, store)
    with TestClient(create_app(repo, store)) as client:
        response = client.get(f"/api/v1/jobs/{job_id}/events")
        assert response.status_code == 200
        assert "event: complete" in response.text
        assert '"state": "succeeded"' in response.text
        events = repo.events(job_id)
        cursor = events[-1]["id"]
        replayed = client.get(f"/api/v1/jobs/{job_id}/events", headers={"Last-Event-ID": str(cursor)})
        assert "id:" not in replayed.text
        assert client.get(f"/api/v1/jobs/{job_id}/export").content.startswith(b"PK")
        saved = client.post(f"/api/v1/jobs/{job_id}/save-capsule").json()["id"]
        assert len(client.get(f"/api/v1/capsules/{saved}").json()["actions"]) == 3


async def test_sdk_upload_through_real_ingestion_contract(repo: Repository, tmp_path: Path) -> None:
    import httpx

    from timeglass.sdk import Recorder

    source = await capture_demo()
    recorder = Recorder()
    recorder.actions = source.actions
    recorder.dependencies = source.dependencies
    recorder.controlled_values = source.controlled_values
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=create_app(repo, ArtifactStore(tmp_path))),
        base_url="http://127.0.0.1",
    ) as client:
        capture_id = await recorder.upload(
            client, project=source.project, revision=source.revision,
            predicate=source.predicate, controls_enabled=True,
        )
        response = await client.get(f"/api/v1/capsules/{capture_id}")
        assert response.status_code == 200
        assert len(response.json()["actions"]) == 8
        assert response.json()["controls_enabled"] is True


async def test_ai_jobs_persist_cache_without_repeating_provider_calls(
    repo: Repository, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import json

    import httpx

    import timeglass.worker as worker
    from timeglass.ai import Explainer

    store = ArtifactStore(tmp_path)
    capsule_id = await seed(repo, store)
    count = 0

    def response(request: httpx.Request) -> httpx.Response:
        nonlocal count
        count += 1
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {
                                    "facts": [
                                        {"text": "The audit reports a duplicate", "event_ids": ["audit"]}
                                    ],
                                    "hypotheses": [],
                                    "missing_evidence": [],
                                    "suggested_checks": [],
                                }
                            )
                        }
                    }
                ]
            },
        )

    monkeypatch.setattr(
        worker, "Explainer", lambda settings: Explainer(settings, transport=httpx.MockTransport(response))
    )
    monkeypatch.setenv("GROQ_API_KEY", "mock-key-not-a-credential")
    for cached in (False, True):
        job_id = repo.enqueue(capsule_id, "explain", {"provider": "groq", "model": "test-model"})
        await run_one(repo, store)
        job = repo.job(job_id)
        assert job["state"] == "succeeded", job
        assert job["result"]["cached"] is cached
    assert count == 1


async def test_worker_recovers_persisted_reduction_after_abrupt_interruption(
    repo: Repository, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import timeglass.worker as worker

    class SimulatedProcessDeath(BaseException):
        pass

    store = ArtifactStore(tmp_path)
    capsule_id = await seed(repo, store)
    job_id = repo.enqueue(capsule_id, "minimize", {"budget": 100})
    original = worker.execute
    calls = 0

    async def interrupted(*args, **kwargs):  # type: ignore[no-untyped-def]
        nonlocal calls
        calls += 1
        if calls == 7:
            raise SimulatedProcessDeath()
        return await original(*args, **kwargs)

    monkeypatch.setattr(worker, "execute", interrupted)
    with pytest.raises(SimulatedProcessDeath):
        await worker.run_one(repo, store)
    with Session(repo.engine) as session, session.begin():
        job = session.get(Job, job_id)
        assert job is not None and job.checkpoint is not None
        assert job.checkpoint["attempts"] == 7
        job.lease_until = now() - timedelta(seconds=1)
    monkeypatch.setattr(worker, "execute", original)
    assert await worker.run_one(repo, store)
    recovered = repo.job(job_id)
    assert recovered["state"] == "succeeded", recovered
    assert recovered["attempts"] == 2
    assert recovered["result"]["reduced_actions"] == 3
    assert recovered["result"]["attempts"] >= 7


async def test_verified_export_job_persists_exact_bundle_and_gc_reference(repo: Repository, tmp_path: Path) -> None:
    import hashlib
    import io
    import zipfile

    store = ArtifactStore(tmp_path)
    capsule_id = await seed(repo, store)
    with TestClient(create_app(repo, store)) as client:
        queued = client.post(f"/api/v1/capsules/{capsule_id}/export-checks", json={})
        assert queued.status_code == 202
        job_id = queued.json()["job_id"]
        assert await run_one(repo, store)
        job = repo.job(job_id)
        assert job["state"] == "succeeded", job
        assert job["result"]["revisions"]["faulty"]["outcome"] == "same_failure"
        assert job["result"]["revisions"]["fixed"]["outcome"] == "passed"
        checksum = job["result"]["export_checksum"]
        downloaded = client.get(f"/api/v1/jobs/{job_id}/export")
        assert downloaded.status_code == 200
        assert hashlib.sha256(downloaded.content).hexdigest() == checksum
        assert checksum in repo.references()
        with zipfile.ZipFile(io.BytesIO(downloaded.content)) as archive:
            assert "test_regression.py" in archive.namelist()
        # Repeated download returns exactly the verified bytes, even with ZIP timestamps.
        assert downloaded.content == client.get(f"/api/v1/jobs/{job_id}/export").content


async def test_recording_filters_use_real_metadata_and_results(repo: Repository, tmp_path: Path) -> None:
    from datetime import UTC, datetime

    store = ArtifactStore(tmp_path)
    capsule_id = await seed(repo, store)
    second = await capture_demo("inventory")
    second.complete = False
    repo.save_capsule(second, store.put(second))
    assert len(repo.capsules(complete=False)) == 1
    assert repo.capsules(complete=False)[0]["id"] == second.id
    assert repo.capsules(query="checkout")[0]["id"] == capsule_id
    assert repo.capsules(project="missing") == []
    assert len(repo.capsules(revision="faulty-v1")) == 2
    assert repo.capsules(recorded_after=datetime(2099, 1, 1, tzinfo=UTC)) == []
    signature = repo.capsules(project=second.project)[0]["failure_signature"]
    assert repo.capsules(failure_signature=signature)[0]["id"] == second.id
    repo.enqueue(capsule_id, "replay", {})
    await run_one(repo, store)
    assert repo.capsules(outcome="same_failure")[0]["id"] == capsule_id
    assert repo.capsules(outcome="untried")[0]["id"] == second.id
