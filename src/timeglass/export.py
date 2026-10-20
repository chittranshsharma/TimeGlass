"""Generate a server-independent pytest bundle from trusted templates."""

import io
import zipfile
from pathlib import Path

from timeglass.models import Capsule, canonical
from timeglass.projects import registered
from timeglass.storage import sanitize_capsule


def export_pytest(capsule: Capsule) -> bytes:
    output = io.BytesIO()
    source_root = Path(__file__).parent
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        if capsule.fixture not in {"checkout-v1", "timeout-v1", "inventory-v1"}:
            project = registered(capsule.fixture)
            if project is None or not project.export_files:
                raise ValueError("custom fixture export requires a trusted adapter and explicit export_files")
            source = Path(project.source_dir).resolve()
            total = 0
            for name in project.export_files:
                relative = Path(name)
                path = source / relative
                if (
                    relative.is_absolute()
                    or ".." in relative.parts
                    or path.is_symlink()
                    or source not in path.resolve().parents
                    or path.suffix not in {".py", ".json", ".toml", ".txt", ".yaml", ".yml"}
                    or any(part.startswith(".") for part in relative.parts)
                    or any(
                        (source / Path(*relative.parts[:index])).is_symlink()
                        for index in range(1, len(relative.parts) + 1)
                    )
                ):
                    raise ValueError("unsafe project export path")
                with path.open("rb") as stream:
                    content = stream.read(1024 * 1024 + 1)
                total += len(content)
                if len(content) > 1024 * 1024 or total > 16 * 1024 * 1024:
                    raise ValueError("project export exceeds size limit")
                archive.writestr("project/" + relative.as_posix(), content)
            archive.writestr(
                "trusted-projects.json",
                canonical(
                    {
                        capsule.fixture: {
                            "factory": project.factory,
                            "source_dir": "project",
                            "export_files": project.export_files,
                        }
                    }
                ),
            )
        archive.writestr("capsule.json", canonical(sanitize_capsule(capsule).model_dump()))
        requirements = [
            "fastapi==0.153.0",
            "httpx==0.28.1",
            "pydantic==2.14.1",
            "opentelemetry-api==1.45.1",
            "sqlalchemy==2.1.5",
            "psycopg[binary]==3.3.6",
            "pytest==9.1.1",
            "pytest-asyncio==1.4.0",
        ]
        archive.writestr("requirements.txt", "\n".join(requirements) + "\n")
        # Package source is from the installed trusted application, never capsule-supplied code.
        for name in [
            "__init__.py",
            "models.py",
            "sdk.py",
            "demo.py",
            "replay.py",
            "fixtures.py",
            "controls.py",
            "policy.py",
            "projects.py",
        ]:
            archive.writestr(f"timeglass/{name}", (source_root / name).read_bytes())
        archive.writestr("pytest.ini", "[pytest]\nasyncio_mode = auto\n")
        archive.writestr(
            "test_regression.py",
            """import os
from pathlib import Path
import pytest
from timeglass.models import Capsule
from timeglass.replay import replay

@pytest.mark.asyncio
async def test_checkout_invariant():
    registry = Path(__file__).with_name("trusted-projects.json")
    if registry.is_file():
        os.environ["TIMEGLASS_TRUSTED_PROJECTS"] = str(registry)
    capsule = Capsule.model_validate_json(Path(__file__).with_name("capsule.json").read_bytes())
    result = await replay(capsule, fixed=os.environ.get("TIMEGLASS_REVISION") == "fixed", fixture_database_url=os.environ.get("TIMEGLASS_FIXTURE_DATABASE_URL"))
    if result_path := os.environ.get("TIMEGLASS_RESULT_FILE"):
        Path(result_path).write_text(result.model_dump_json(), encoding="utf-8")
    assert result.outcome == "passed", result.model_dump()
""",
        )
        archive.writestr(
            "README.md",
            """# Timeglass regression bundle

This bundle runs without a Timeglass API server. It contains a JSON recording,
a replay runtime, and a trusted built-in fixture or explicitly allowlisted custom adapter.

Install requirements in a fresh virtual environment, then run `python -m pytest -q`.
The original faulty fixture should FAIL the regression assertion.
Set `TIMEGLASS_REVISION=fixed` in your shell and rerun; the corrected fixture should PASS.
Built-in fixtures execute locally with controlled playback. A custom project includes only
the source files its owner explicitly listed in the trusted adapter's export_files.
Install any additional dependencies required by that project before running its test.
Recorded dependency responses never go to a live payment service.
""",
        )
    return output.getvalue()
