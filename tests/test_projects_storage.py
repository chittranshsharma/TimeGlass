import asyncio
import io
import json
import os
import subprocess
import sys
import time
import zipfile
from pathlib import Path

import pytest

from timeglass.demo import capture_demo
from timeglass.export import export_pytest
from timeglass.replay import replay
from timeglass.storage import ArtifactStore


def test_quota_and_reference_safe_collection(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TIMEGLASS_MAX_STORAGE_MB", "1")
    store = ArtifactStore(tmp_path)
    capsule = asyncio.run(capture_demo())
    retained = store.put(capsule)
    orphan = capsule.model_copy(deep=True)
    orphan.id = "unreferenced"
    removable = store.put(orphan)
    earlier = time.time() - 3700
    for checksum in (retained, removable):
        os.utime(store.path(checksum), (earlier, earlier))
    assert store.collect({retained})["artifacts"] == 1
    assert store.get(removable)
    assert store.collect({retained}, dry_run=False)["artifacts"] == 1
    assert store.get(retained)
    assert not store.path(removable).exists()
    large = capsule.model_copy(deep=True)
    large.actions[0].request.body = {"data": os.urandom(1200000).hex()}
    with pytest.raises(ValueError, match="quota"):
        store.put(large)
    assert store.stats()["artifacts"] == 1


def test_trusted_custom_factory_and_portable_export(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    module = "timeglass_test_adapter"
    (tmp_path / f"{module}.py").write_text(
        """from contextlib import contextmanager
from fastapi import FastAPI
@contextmanager
def fixture(*, transport, fixed, controlled):
    app = FastAPI()
    @app.get("/probe")
    async def probe():
        return {"violation": None if fixed else "custom_defect"}
    yield app
""",
        encoding="utf-8",
    )
    registry = tmp_path / "registry.json"
    registry.write_text(
        json.dumps(
            {
                "custom-v1": {
                    "factory": f"{module}:fixture",
                    "source_dir": str(tmp_path),
                    "export_files": [f"{module}.py"],
                }
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("TIMEGLASS_TRUSTED_PROJECTS", str(registry))
    source = asyncio.run(capture_demo()).model_copy(deep=True)
    source.fixture = "custom-v1"
    source.actions = [source.actions[-1]]
    source.actions[0].request.path = "/probe"
    source.actions[0].response.body = {"violation": "custom_defect"}
    source.dependencies = []
    source.controlled_values = []
    source.controls_enabled = False
    source.predicate.equals = "custom_defect"
    assert asyncio.run(replay(source)).outcome == "same_failure"
    assert asyncio.run(replay(source, fixed=True)).outcome == "passed"
    exported = tmp_path / "exported"
    with zipfile.ZipFile(io.BytesIO(export_pytest(source))) as archive:
        archive.extractall(exported)
    env = {
        **os.environ,
        "PYTHONPATH": str(exported),
        "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1",
        "TIMEGLASS_REVISION": "fixed",
    }
    command = [sys.executable, "-m", "pytest", "-p", "pytest_asyncio.plugin", "-q", "test_regression.py"]
    result = subprocess.run(command, cwd=exported, env=env, capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stdout + result.stderr


def test_custom_export_rejects_untrusted_or_unlisted_source(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TIMEGLASS_TRUSTED_PROJECTS", str(tmp_path / "not-registered.json"))
    source = asyncio.run(capture_demo())
    source.fixture = "untrusted"
    with pytest.raises(ValueError, match="trusted adapter"):
        export_pytest(source)
