import asyncio
import multiprocessing
import os
from pathlib import Path

import pytest
from sqlalchemy import text

from timeglass.database import Repository, open_repository
from timeglass.demo import capture_demo
from timeglass.settings import data_dir, database_url, home_dir, load_local_env


def claim_once(url: str, results: "multiprocessing.Queue[bool]") -> None:
    repository = Repository(url)
    results.put(repository.claim() is not None)
    repository.engine.dispose()


def test_competing_processes_claim_a_job_once(tmp_path: Path) -> None:
    url = f"sqlite:///{(tmp_path / 'tg.db').as_posix()}"
    repository = open_repository(url)
    capsule = asyncio.run(capture_demo())
    repository.save_capsule(capsule, "0" * 64)
    job_id = repository.enqueue(capsule.id, "replay", {})
    context = multiprocessing.get_context("spawn")
    results: multiprocessing.Queue[bool] = context.Queue()
    processes = [context.Process(target=claim_once, args=(url, results)) for _ in range(4)]
    for process in processes:
        process.start()
    assert sorted(results.get(timeout=30) for _ in processes) == [False, False, False, True]
    for process in processes:
        process.join(30)
        assert process.exitcode == 0
    assert repository.job(job_id)["attempts"] == 1
    assert repository.job(job_id)["created_at"].endswith("+00:00")
    repository.engine.dispose()


def test_newer_database_is_refused_and_unchanged(tmp_path: Path) -> None:
    url = f"sqlite:///{(tmp_path / 'tg.db').as_posix()}"
    repository = open_repository(url)
    with repository.engine.begin() as connection:
        connection.execute(text("UPDATE alembic_version SET version_num = '9999'"))
    with pytest.raises(ValueError, match="newer"):
        open_repository(url)
    with pytest.raises(ValueError, match="newer"):
        repository.healthy()
    repository.engine.dispose()


def test_running_job_is_claimable_at_once_after_release(tmp_path: Path) -> None:
    repository = open_repository(f"sqlite:///{(tmp_path / 'tg.db').as_posix()}")
    capsule = asyncio.run(capture_demo())
    repository.save_capsule(capsule, "0" * 64)
    repository.enqueue(capsule.id, "replay", {})
    first = repository.claim()
    assert first is not None and repository.claim() is None
    repository.release_running()
    second = repository.claim()
    assert second is not None and second["lease_token"] != first["lease_token"]
    repository.engine.dispose()


def test_a_deliberate_stop_never_uses_up_attempts(tmp_path: Path) -> None:
    repository = open_repository(f"sqlite:///{(tmp_path / 'tg.db').as_posix()}")
    capsule = asyncio.run(capture_demo())
    repository.save_capsule(capsule, "0" * 64)
    job_id = repository.enqueue(capsule.id, "replay", {})
    for _ in range(4):
        claim = repository.claim()
        assert claim is not None
        repository.release(job_id, "someone else's token")
        assert repository.job(job_id)["state"] == "running"
        repository.release(job_id, claim["lease_token"])
    assert (repository.job(job_id)["state"], repository.job(job_id)["attempts"]) == ("queued", 0)
    # Crashes still count, so a job that kills its worker cannot loop forever.
    for _ in range(3):
        assert repository.claim() is not None
        repository.release_running()
    assert repository.claim() is None and repository.job(job_id)["state"] == "failed"
    repository.engine.dispose()


def test_a_file_that_is_not_a_database_is_explained(tmp_path: Path) -> None:
    (tmp_path / "tg.db").write_bytes(b"not a database, but long enough to be read as one" * 40)
    with pytest.raises(ValueError, match="cannot open"):
        open_repository(f"sqlite:///{(tmp_path / 'tg.db').as_posix()}")


def test_defaults_follow_home_and_overrides(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    for name in ("TIMEGLASS_DATABASE_URL", "TIMEGLASS_DATA_DIR", "TIMEGLASS_ENV_FILE", "GROQ_API_KEY"):
        monkeypatch.setenv(name, "")
        monkeypatch.delenv(name)
    home, project = tmp_path / "home", tmp_path / "project"
    home.mkdir()
    project.mkdir()
    monkeypatch.setenv("TIMEGLASS_HOME", str(home))
    monkeypatch.chdir(project)
    assert home_dir() == home.resolve()
    assert database_url() == f"sqlite:///{(home.resolve() / 'timeglass.db').as_posix()}"
    assert data_dir() == home.resolve() / "artifacts"
    (home / ".env").write_text("GROQ_API_KEY=home\nTIMEGLASS_DATA_DIR=from-home\n", encoding="utf-8")
    (project / ".env").write_text("GROQ_API_KEY=project\n", encoding="utf-8")
    load_local_env()
    assert os.environ["GROQ_API_KEY"] == "project"
    assert data_dir() == Path("from-home")


def test_unsupported_database_urls_are_rejected() -> None:
    for url in ("mysql://localhost/x", "sqlite://", "sqlite:///:memory:"):
        with pytest.raises(ValueError):
            Repository(url)
