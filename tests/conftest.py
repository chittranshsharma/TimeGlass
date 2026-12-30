import os
import tempfile
from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy import delete
from sqlalchemy.orm import Session

# Set before any timeglass import so no test can touch the developer's real workspace.
os.environ["TIMEGLASS_HOME"] = tempfile.mkdtemp(prefix="timeglass-test-home-")

from timeglass.database import CapsuleRecord, Job, Repository, open_repository  # noqa: E402


def postgres() -> Repository:
    url = os.environ.get("TIMEGLASS_TEST_DATABASE_URL")
    if not url:
        pytest.skip("set TIMEGLASS_TEST_DATABASE_URL to a migrated disposable PostgreSQL database")
    if not url.rsplit("/", 1)[-1].endswith("_test"):
        pytest.fail("integration tests require a database name ending in _test")
    repository = Repository(url)
    with Session(repository.engine) as session, session.begin():
        session.execute(delete(Job))
        session.execute(delete(CapsuleRecord))
    return repository


@pytest.fixture
def postgres_repo() -> Iterator[Repository]:
    repository = postgres()
    yield repository
    repository.engine.dispose()


@pytest.fixture(params=["sqlite", pytest.param("postgres", marks=pytest.mark.postgres)])
def repo(request: pytest.FixtureRequest, tmp_path: Path) -> Iterator[Repository]:
    repository = (
        postgres() if request.param == "postgres" else open_repository(f"sqlite:///{(tmp_path / 'tg.db').as_posix()}")
    )
    yield repository
    repository.engine.dispose()
