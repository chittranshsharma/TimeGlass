"""Verify the actual exported test in a disposable directory without API access."""

import asyncio
import io
import os
import sys
import tempfile
import time
import zipfile
from pathlib import Path
from typing import Any

from timeglass.execution import DETACHED, Control, ExecutionCancelled, ExecutionFailed
from timeglass.export import export_pytest
from timeglass.models import Capsule, ReplayResult


async def verify_export(capsule: Capsule, control: Control, *, bundle: bytes | None = None) -> dict[str, Any]:
    started = time.perf_counter()
    with tempfile.TemporaryDirectory(prefix="timeglass-export-") as directory:
        root = Path(directory)
        # Archive paths come only from trusted export templates and validated source allowlists.
        with zipfile.ZipFile(io.BytesIO(bundle if bundle is not None else export_pytest(capsule))) as archive:
            archive.extractall(root)
        results = {}
        for revision in ("faulty", "fixed"):
            output = root / f"{revision}-result.json"
            env = {key: value for key, value in os.environ.items() if key.upper() in {"PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "COMSPEC"}}
            env.update({"PYTHONPATH": str(root), "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1", "TIMEGLASS_REVISION": revision, "TIMEGLASS_RESULT_FILE": str(output)})
            process = await asyncio.create_subprocess_exec(sys.executable, "-m", "pytest", "-p", "pytest_asyncio.plugin", "-q", "--tb=no", "test_regression.py", cwd=root, env=env, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL, **DETACHED)
            try:
                deadline = time.monotonic() + 30
                while process.returncode is None:
                    if await control():
                        raise ExecutionCancelled()
                    if time.monotonic() > deadline:
                        raise ExecutionFailed("export verification exceeded its time limit")
                    try:
                        await asyncio.wait_for(process.wait(), .25)
                    except TimeoutError:
                        pass
                expected_exit = 1 if revision == "faulty" else 0
                if process.returncode != expected_exit or not output.is_file():
                    raise ExecutionFailed("exported test could not run correctly; check fixture and installed application dependencies")
                with output.open("rb") as stream:
                    payload = stream.read(16 * 1024 * 1024 + 1)
                if len(payload) > 16 * 1024 * 1024:
                    raise ExecutionFailed("export verification result exceeds limit")
                result = ReplayResult.model_validate_json(payload)
                expected_outcome = "same_failure" if revision == "faulty" else "passed"
                if result.outcome != expected_outcome:
                    raise ExecutionFailed("exported test did not distinguish the target defect from the corrected revision")
                results[revision] = {"exit_code": process.returncode, "outcome": result.outcome}
            finally:
                if process.returncode is None:
                    process.kill()
                    await process.wait()
        return {"verified": True, "revisions": results, "duration_ms": (time.perf_counter() - started) * 1000, "environment": "standalone subprocess; installed verification dependencies; no Timeglass API"}
