"""Loopback-only application API. Migrations and workers are explicit processes."""

import asyncio
import json
import os
from collections.abc import AsyncIterator
from datetime import datetime
from pathlib import Path
from typing import Annotated, Any, Literal
from urllib.parse import urlsplit

import httpx
from fastapi import FastAPI, Header, HTTPException, Query
from fastapi import Request as HTTPRequest
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import Field, ValidationError
from sqlalchemy.exc import SQLAlchemyError

from timeglass import __version__
from timeglass.ai import AISettings, AIUnavailable, Explainer
from timeglass.database import Repository, open_repository
from timeglass.demo import capture_demo
from timeglass.execution import docker_path, docker_ready, runner_ready
from timeglass.export import export_pytest
from timeglass.models import (
    UNCONFIRMED,
    Action,
    Capsule,
    Contract,
    ControlledValue,
    Dependency,
    Predicate,
    digest,
)
from timeglass.policy import CapturePolicy
from timeglass.sdk import ASGIApp, ASGIMessage, Receive, Send
from timeglass.settings import data_dir, load_local_env
from timeglass.storage import MAX_CAPSULE_BYTES, ArtifactStore


class LocalBoundary:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: ASGIMessage, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        headers = {k.decode().lower(): v.decode() for k, v in scope["headers"]}
        host = urlsplit("http://" + headers.get("host", "")).hostname
        origin = headers.get("origin")
        allowed = {"localhost", "127.0.0.1", "::1", "testserver"}
        if host not in allowed or (
            origin
            and (urlsplit(origin).hostname not in allowed or urlsplit(origin).scheme not in {"http", "https"})
        ):
            response = JSONResponse({"detail": "Timeglass accepts loopback requests only"}, status_code=403)
            await response(scope, receive, send)
            return
        messages = []
        size = 0
        while True:
            message = await receive()
            size += len(message.get("body", b""))
            if size > MAX_CAPSULE_BYTES:
                await JSONResponse({"detail": "request exceeds 8 MiB limit"}, status_code=413)(
                    scope, receive, send
                )
                return
            messages.append(message)
            if message["type"] == "http.disconnect" or not message.get("more_body", False):
                break
        index = 0

        async def buffered() -> ASGIMessage:
            nonlocal index
            if index < len(messages):
                result = messages[index]
                index += 1
                return result
            return await receive()

        await self.app(scope, buffered, send)


class RunConfig(Contract):
    fixed: bool = False
    budget: int = Field(default=100, ge=6, le=1000)
    execution: Literal["native", "docker"] = "native"
    simplify_payloads: bool = True


class CompareConfig(Contract):
    source_job: str = Field(max_length=80)
    execution: Literal["native", "docker"] = "native"


class CaptureStart(Contract):
    project: str = Field(min_length=1, max_length=120)
    revision: str = Field(max_length=200)
    fixture: str = Field(default="checkout-v1", pattern=r"^[a-zA-Z0-9_-]{1,80}$")
    policy: CapturePolicy = Field(default_factory=CapturePolicy)


class CaptureBatch(Contract):
    ingestion_id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,80}$")
    actions: list[Action] = Field(default_factory=list, max_length=1000)
    dependencies: list[Dependency] = Field(default_factory=list, max_length=10000)
    controlled_values: list[ControlledValue] = Field(default_factory=list, max_length=10000)


class CaptureComplete(Contract):
    predicate: Predicate
    controls_enabled: bool = False
    limitations: list[str] = Field(default_factory=list, max_length=100)


class CollectionConfig(Contract):
    dry_run: bool = True


def dashboard_dir() -> Path:
    return Path(os.environ.get("TIMEGLASS_WEB_DIR") or Path(__file__).resolve().parent / "web")


def create_app(repo: Repository | None = None, store: ArtifactStore | None = None) -> FastAPI:
    load_local_env()
    application = FastAPI(title="Timeglass", version=__version__)
    application.add_middleware(LocalBoundary)
    artifact_store = store or ArtifactStore(data_dir())
    database = repo or open_repository()

    @application.exception_handler(KeyError)
    async def missing_handler(request: Any, exc: KeyError) -> JSONResponse:
        return JSONResponse({"detail": "resource not found"}, status_code=404)

    @application.exception_handler(SQLAlchemyError)
    async def database_handler(request: Any, exc: SQLAlchemyError) -> JSONResponse:
        return JSONResponse(
            {"detail": "database unavailable or migrations missing; run timeglass doctor"}, status_code=503
        )

    @application.exception_handler(ValueError)
    async def invalid_handler(request: Any, exc: ValueError) -> JSONResponse:
        return JSONResponse(
            {"detail": "invalid capsule, expired session, integrity error, or configured limit exceeded"},
            status_code=422,
        )

    def persist(capsule: Capsule) -> dict[str, str]:
        checksum = artifact_store.put(capsule)
        database.save_capsule(capsule, checksum)
        return {"id": capsule.id, "checksum": checksum}

    async def require_runner(execution: str) -> None:
        if execution != "docker":
            return
        if not await docker_ready():
            raise HTTPException(
                409, "Docker engine is not running. Start it or explicitly choose native execution."
            )
        if not await runner_ready():
            raise HTTPException(
                409, "The Timeglass runner image is not on this computer. Build it, or choose native execution."
            )

    def require_reduction(job_id: str, capsule_id: str) -> None:
        source = database.job(job_id)
        if (
            source["capsule_id"] != capsule_id
            or source["kind"] != "minimize"
            or source["state"] != "succeeded"
            or source["result"]["reason"] in UNCONFIRMED
        ):
            raise HTTPException(409, "a confirmed shorter example is required")

    def load(capsule_id: str) -> Capsule:
        return artifact_store.get(database.checksum(capsule_id))

    @application.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "execution": "trusted subprocess or explicit Docker runner"}

    @application.get("/ready")
    def ready() -> dict[str, bool]:
        return {"database": database.healthy()}

    @application.post("/api/v1/demo/capture", status_code=201)
    async def demo_capture(
        defect: Literal["duplicate", "timeout", "inventory"] = "duplicate",
    ) -> dict[str, str]:
        return persist(await capture_demo(defect))

    @application.get("/api/v1/status")
    async def status() -> dict[str, Any]:
        return {
            "version": __version__,
            "database": database.healthy(),
            "database_kind": database.dialect,
            "docker_installed": docker_path() is not None,
            "docker_ready": await docker_ready(),
            "runner_ready": await runner_ready(),
            "groq_configured": bool(os.environ.get("GROQ_API_KEY")),
            "ai_required": False,
            "storage": artifact_store.stats(),
            "fixtures": ["checkout-v1", "timeout-v1", "inventory-v1"],
        }

    @application.get("/api/v1/storage")
    def storage() -> dict[str, int]:
        return artifact_store.stats()

    @application.post("/api/v1/storage/collect")
    def collect(config: CollectionConfig) -> dict[str, object]:
        return artifact_store.collect(database.references(), dry_run=config.dry_run)

    @application.post("/api/v1/captures", status_code=201)
    def start_capture(config: CaptureStart) -> dict[str, str]:
        return {
            "id": database.start_capture(
                config.project, config.fixture, config.revision, config.policy.model_dump()
            )
        }

    @application.post("/api/v1/captures/{capture_id}/events", status_code=202)
    def capture_events(capture_id: str, batch: CaptureBatch) -> dict[str, str]:
        database.append_capture(capture_id, batch.model_dump())
        return {"status": "accepted"}

    @application.post("/api/v1/captures/{capture_id}/complete", status_code=201)
    def complete_capture(capture_id: str, config: CaptureComplete) -> dict[str, str]:
        record = database.capture(capture_id)
        capsule = Capsule(
            id=capture_id,
            project=record["project"],
            revision=record["revision"],
            fixture=record["fixture"],
            actions=record["data"]["actions"],
            dependencies=record["data"]["dependencies"],
            controlled_values=record["data"]["controlled_values"],
            captured_at=record["created_at"],
            predicate=config.predicate,
            controls_enabled=config.controls_enabled,
            complete=not config.limitations,
            limitations=config.limitations,
        )
        response = persist(capsule)
        database.close_capture(capture_id, record["data"])
        return response

    @application.post("/api/v1/capsules", status_code=201)
    def import_capsule(capsule: Capsule) -> dict[str, str]:
        try:
            return persist(capsule)
        except ValueError as exc:
            raise HTTPException(409, "capsule id/content conflict or storage limit") from exc

    @application.get("/api/v1/capsules")
    def capsules(
        limit: Annotated[int, Query(ge=1, le=100)] = 50, offset: Annotated[int, Query(ge=0)] = 0,
        q: Annotated[str, Query(max_length=200)] = "", project: Annotated[str, Query(max_length=120)] = "",
        revision: Annotated[str, Query(max_length=200)] = "", complete: bool | None = None,
        outcome: Literal["", "same_failure", "passed", "different_failure", "inconclusive", "untried"] = "",
        recorded_after: datetime | None = None, failure_signature: Annotated[str, Query(max_length=64)] = "",
    ) -> list[dict[str, Any]]:
        return database.capsules(limit=limit, offset=offset, query=q, project=project, revision=revision, complete=complete, outcome=outcome, recorded_after=recorded_after, failure_signature=failure_signature)

    @application.get("/api/v1/capsules/{capsule_id}")
    def capsule_detail(capsule_id: str) -> Capsule:
        return load(capsule_id)

    @application.get("/api/v1/capsules/{capsule_id}/jobs")
    def capsule_jobs(capsule_id: str) -> list[dict[str, Any]]:
        database.checksum(capsule_id)
        return database.jobs(capsule_id)

    @application.get("/api/v1/capsules/{capsule_id}/download")
    def download_capsule(capsule_id: str) -> Response:
        return Response(
            load(capsule_id).model_dump_json(indent=2),
            media_type="application/json",
            headers={"Content-Disposition": 'attachment; filename="timeglass-capsule.json"'},
        )

    @application.post("/api/v1/capsules/{capsule_id}/replays", status_code=202)
    async def schedule_replay(capsule_id: str, config: RunConfig) -> dict[str, str]:
        await require_runner(config.execution)
        return {"job_id": database.enqueue(capsule_id, "replay", config.model_dump())}

    @application.post("/api/v1/capsules/{capsule_id}/minimizations", status_code=202)
    async def schedule_minimize(capsule_id: str, config: RunConfig) -> dict[str, str]:
        await require_runner(config.execution)
        return {"job_id": database.enqueue(capsule_id, "minimize", config.model_dump())}

    @application.post("/api/v1/capsules/{capsule_id}/comparisons", status_code=202)
    async def schedule_compare(capsule_id: str, config: CompareConfig) -> dict[str, str]:
        """Run the shortened steps against the broken version, then the fixed one."""
        require_reduction(config.source_job, capsule_id)
        await require_runner(config.execution)
        return {"job_id": database.enqueue(capsule_id, "compare", config.model_dump())}

    @application.get("/api/v1/jobs/{job_id}")
    def job(job_id: str) -> dict[str, Any]:
        return database.job(job_id)

    @application.get("/api/v1/jobs/{job_id}/events")
    async def job_events(
        job_id: str,
        request: HTTPRequest,
        last_event_id: Annotated[str | None, Header()] = None,
        after: int = 0,
    ) -> StreamingResponse:
        database.job(job_id)
        try:
            cursor = max(0, int(last_event_id or after))
        except ValueError as exc:
            raise HTTPException(422, "invalid event cursor") from exc

        async def stream() -> AsyncIterator[str]:
            nonlocal cursor
            while not await request.is_disconnected():
                events = await asyncio.to_thread(database.events, job_id, cursor)
                for event in events:
                    cursor = event["id"]
                    yield f"id: {cursor}\ndata: {json.dumps(event['data'])}\n\n"
                state = await asyncio.to_thread(database.job, job_id)
                if state["state"] in {"succeeded", "failed", "cancelled"} and len(events) < 200:
                    yield f"event: complete\ndata: {json.dumps({'state': state['state']})}\n\n"
                    return
                yield ": keepalive\n\n"
                await asyncio.sleep(0.5)

        return StreamingResponse(
            stream(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    @application.post("/api/v1/jobs/{job_id}/save-capsule", status_code=201)
    def save_reduction(job_id: str) -> dict[str, str]:
        record = database.job(job_id)
        if (
            record["kind"] != "minimize"
            or record["state"] != "succeeded"
            or record["result"]["reason"] in UNCONFIRMED
        ):
            raise HTTPException(409, "job does not have a verified reduced capsule")
        capsule = Capsule.model_validate(record["result"]["capsule"])
        capsule.id = digest({"job": job_id, "reduced": True})[:32]
        return persist(capsule)

    @application.get("/api/v1/jobs/{job_id}/export")
    def export_reduction(job_id: str) -> Response:
        record = database.job(job_id)
        if record["kind"] == "verify_export" and record["state"] == "succeeded":
            return Response(artifact_store.get_bytes(record["result"]["export_checksum"]), media_type="application/zip", headers={"Content-Disposition": 'attachment; filename="timeglass-verified-test.zip"'})
        if (
            record["kind"] != "minimize"
            or record["state"] != "succeeded"
            or record["result"]["reason"] in UNCONFIRMED
        ):
            raise HTTPException(409, "job does not have a verified reduced capsule")
        capsule = Capsule.model_validate(record["result"]["capsule"])
        return Response(
            export_pytest(capsule),
            media_type="application/zip",
            headers={"Content-Disposition": 'attachment; filename="timeglass-reduced-regression.zip"'},
        )

    @application.post("/api/v1/jobs/{job_id}/cancel", status_code=202)
    def cancel(job_id: str) -> dict[str, str]:
        database.cancel(job_id)
        return {"status": "cancellation requested"}

    @application.post("/api/v1/capsules/{capsule_id}/export-checks", status_code=202)
    def schedule_export_check(capsule_id: str, config: dict[str, str] | None = None) -> dict[str, str]:
        source_job = (config or {}).get("source_job")
        if source_job:
            require_reduction(source_job, capsule_id)
        return {"job_id": database.enqueue(capsule_id, "verify_export", {"source_job": source_job} if source_job else {})}

    @application.get("/api/v1/capsules/{capsule_id}/export")
    def export(capsule_id: str) -> Response:
        return Response(
            export_pytest(load(capsule_id)),
            media_type="application/zip",
            headers={"Content-Disposition": 'attachment; filename="timeglass-regression.zip"'},
        )

    @application.post("/api/v1/capsules/{capsule_id}/explanations")
    async def explain(capsule_id: str, settings: AISettings) -> Any:
        try:
            return (await Explainer(settings).explain(load(capsule_id))).model_dump()
        except (AIUnavailable, httpx.HTTPError, ValueError, ValidationError, KeyError) as exc:
            # Keep remote response bodies and credentials out of API errors.
            raise HTTPException(
                422, "explanation unavailable; check provider, selected model, rate limits, and evidence size"
            ) from exc

    @application.post("/api/v1/capsules/{capsule_id}/explanation-jobs", status_code=202)
    def schedule_explanation(capsule_id: str, settings: AISettings) -> dict[str, str]:
        if settings.provider == "off" or not settings.model:
            raise HTTPException(422, "select Groq or local Ollama and an installed/available model")
        settings.endpoint()
        return {"job_id": database.enqueue(capsule_id, "explain", settings.model_dump())}

    @application.get("/api/v1/ai/models")
    async def models(provider: str = "off") -> list[str]:
        try:
            available = await Explainer(AISettings.model_validate({"provider": provider})).models()
            return (
                [name for name in available if name in {"openai/gpt-oss-20b", "openai/gpt-oss-120b"}]
                if provider == "groq"
                else available
            )
        except (AIUnavailable, httpx.HTTPError, ValueError) as exc:
            raise HTTPException(422, "provider unavailable") from exc

    dashboard = dashboard_dir()
    if (dashboard / "assets").is_dir():
        application.mount("/assets", StaticFiles(directory=dashboard / "assets"), name="assets")

    @application.get("/", include_in_schema=False)
    def dashboard_index() -> Response:
        if (dashboard / "index.html").is_file():
            return FileResponse(dashboard / "index.html")
        return JSONResponse({"message": "Build the React dashboard with pnpm build. API reference: /docs"})

    return application
