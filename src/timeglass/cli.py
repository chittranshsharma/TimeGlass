"""Server-independent local workflows plus explicit API/worker entry points."""

import asyncio
import json
import os
import re
import shutil
from pathlib import Path
from typing import Annotated

import typer
from rich import print

from timeglass.ai import AISettings, Explainer
from timeglass.database import open_repository, sqlite_path
from timeglass.demo import capture_demo
from timeglass.execution import docker_path, docker_ready
from timeglass.export import export_pytest
from timeglass.minimize import minimize
from timeglass.models import Capsule
from timeglass.projects import registry_path
from timeglass.replay import replay
from timeglass.settings import data_dir, database_url, env_files, load_local_env
from timeglass.storage import ArtifactStore, load_capsule
from timeglass.worker import run_forever, run_one, worker_lock

load_local_env()

app = typer.Typer(no_args_is_help=True, help="Timeglass: capture → replay → minimize → regression test")


def read_capsule(path: Path) -> Capsule:
    with path.open("rb") as stream:
        return load_capsule(stream.read(8 * 1024 * 1024 + 1))


@app.command()
def doctor() -> None:
    """Report actual runtime availability; never claim untested services are ready."""
    print(
        {
            "docker_on_path": shutil.which("docker") is not None,
            "docker_installed": docker_path() is not None,
            "docker_engine_ready": asyncio.run(docker_ready()),
            "ollama_on_path": shutil.which("ollama") is not None,
            "groq_key_configured": bool(os.environ.get("GROQ_API_KEY")),
            "database": "sqlite" if database_url().startswith("sqlite") else "postgresql",
            # Never print a PostgreSQL URL: it may contain a password.
            "database_file": str(sqlite_path(database_url()) or "not a file"),
            "artifacts": str(data_dir().resolve()),
            "trusted_projects": str(registry_path()),
            "env_files": [str(path) for path in env_files() if path.is_file()],
            "ai_required": False,
        }
    )
    try:
        print({"database_healthy": open_repository().healthy()})
    except Exception as exc:
        # Our own messages are safe to print; a driver's message may contain the connection details.
        detail = str(exc) if isinstance(exc, ValueError) else type(exc).__name__
        print({"database_healthy": False, "error": detail})
        raise typer.Exit(1) from None


@app.command("trust-project")
def trust_project(
    fixture: str,
    factory: Annotated[str, typer.Option()],
    source: Annotated[Path, typer.Option()],
    export_file: Annotated[list[str] | None, typer.Option()] = None,
) -> None:
    """Explicitly trust a local fixture factory. Never called by capsule import."""
    from filelock import FileLock

    from timeglass.projects import TrustedProject

    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,80}", fixture):
        raise typer.BadParameter("invalid fixture identifier")
    project = TrustedProject(
        factory=factory, source_dir=str(source.resolve(strict=True)), export_files=export_file or []
    )
    path = registry_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with FileLock(str(path) + ".lock"):
        records = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        if fixture in records:
            raise typer.BadParameter(
                "fixture already registered; edit your local trust registry explicitly to change it"
            )
        records[fixture] = project.model_dump()
        path.write_text(json.dumps(records, indent=2), encoding="utf-8")
    print({"trusted_fixture": fixture, "registry": str(path)})


@app.command("demo")
def demo_command(output: Annotated[Path, typer.Option("--output", "-o")] = Path("capsule.json")) -> None:
    """Capture the trusted duplicate-webhook fixture without an API server."""
    capsule = asyncio.run(capture_demo())
    with output.open("x", encoding="utf-8") as stream:
        stream.write(capsule.model_dump_json(indent=2))
    print({"capsule": str(output), "actions": len(capsule.actions), "complete": capsule.complete})


@app.command("replay")
def replay_command(path: Path, fixed: bool = False) -> None:
    result = asyncio.run(
        replay(
            read_capsule(path),
            fixed=fixed,
            fixture_database_url=os.environ.get("TIMEGLASS_FIXTURE_DATABASE_URL"),
        )
    )
    typer.echo(result.model_dump_json(indent=2))
    if result.outcome not in {"same_failure", "passed"}:
        raise typer.Exit(2)


@app.command("minimize")
def minimize_command(
    path: Path,
    output: Annotated[Path, typer.Option("--output", "-o")] = Path("reduced.json"),
    budget: int = 100,
) -> None:
    async def runner(capsule: Capsule):  # type: ignore[no-untyped-def]
        return await replay(capsule, fixture_database_url=os.environ.get("TIMEGLASS_FIXTURE_DATABASE_URL"))

    result = asyncio.run(minimize(read_capsule(path), budget=budget, runner=runner))
    if result.reason in {"unstable_baseline", "validation_failed"}:
        typer.echo(result.model_dump_json(indent=2))
        raise typer.Exit(2)
    with output.open("x", encoding="utf-8") as stream:
        stream.write(result.capsule.model_dump_json(indent=2))
    print(
        {
            "output": str(output),
            "original": result.original_actions,
            "reduced": result.reduced_actions,
            "attempts": result.attempts,
            "reason": result.reason,
        }
    )


@app.command("export")
def export_command(
    path: Path, output: Annotated[Path, typer.Option("--output", "-o")] = Path("regression.zip")
) -> None:
    with output.open("xb") as stream:
        stream.write(export_pytest(read_capsule(path)))
    print({"output": str(output), "verification": "run exported pytest against faulty and fixed revisions"})


@app.command("verify")
def verify_command(path: Path) -> None:
    capsule = read_capsule(path)
    print({"id": capsule.id, "schema_version": capsule.schema_version, "complete": capsule.complete})


@app.command("explain")
def explain_command(
    path: Path,
    provider: Annotated[str, typer.Option()],
    model: Annotated[str, typer.Option()],
    ollama_url: str = "http://127.0.0.1:11434",
) -> None:
    settings = AISettings.model_validate({"provider": provider, "model": model, "ollama_url": ollama_url})
    report = asyncio.run(Explainer(settings).explain(read_capsule(path)))
    typer.echo(report.model_dump_json(indent=2))


@app.command("up")
def up(
    port: Annotated[int | None, typer.Option(help="Use exactly this port. By default, the first free port from 8765.")] = None,
    browser: Annotated[bool, typer.Option(help="Open the dashboard in your browser.")] = True,
) -> None:
    """Start Timeglass: database, dashboard and worker, with nothing else to install."""
    from sqlalchemy.exc import SQLAlchemyError

    from timeglass.up import run

    try:
        run(port, browser)
    except ValueError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(1) from None
    except SQLAlchemyError:
        typer.echo("The configured database cannot be opened. Check TIMEGLASS_DATABASE_URL and its migrations.", err=True)
        raise typer.Exit(1) from None


@app.command("serve")
def serve(port: int = 8765) -> None:
    import uvicorn

    uvicorn.run("timeglass.api:create_app", factory=True, host="127.0.0.1", port=port)


@app.command("index-recordings")
def index_recordings() -> None:
    """Populate new search metadata from integrity-checked existing recordings."""
    repo = open_repository()
    store = ArtifactStore(data_dir())
    count = 0
    while records := repo.capsules(limit=50, offset=count):
        for record in records:
            repo.index_capsule(store.get(repo.checksum(record["id"])))
            count += 1
    print({"indexed_recordings": count})


@app.command("worker")
def worker(once: bool = False) -> None:
    try:
        with worker_lock(database_url()):
            repo = open_repository()
            repo.release_running()
            store = ArtifactStore(data_dir())
            asyncio.run(run_one(repo, store) if once else run_forever(repo, store))
    except ValueError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(1) from None


if __name__ == "__main__":
    app()
