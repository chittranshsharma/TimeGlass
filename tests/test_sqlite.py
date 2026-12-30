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
