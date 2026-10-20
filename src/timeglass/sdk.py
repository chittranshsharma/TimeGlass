"""Bounded ASGI and HTTPX capture for explicitly grouped sequential scenarios."""

import json
import re
import time
from collections.abc import AsyncIterator, Awaitable, Callable, MutableMapping
from contextvars import ContextVar
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import httpx
from opentelemetry import trace
from pydantic import ValidationError

from timeglass.models import (
    Action,
    ControlledValue,
    Dependency,
    ExceptionEvidence,
    Predicate,
    Request,
    Response,
    canonical,
    exception_signature,
    identifier,
)
from timeglass.policy import CapturePolicy

scope_id: ContextVar[str | None] = ContextVar("timeglass_scope", default=None)
SECRET_KEYS = {
    "authorization",
    "cookie",
    "set_cookie",
    "password",
    "token",
    "api_key",
    "x_api_key",
    "secret",
    "access_token",
    "refresh_token",
    "client_secret",
    "private_key",
}
MAX_BODY = 64 * 1024
MAX_ACTIONS = 1000
MAX_DEPENDENCIES = 10000


def redact(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            k: "[REDACTED]" if k.lower().replace("-", "_") in SECRET_KEYS else redact(v)
            for k, v in value.items()
        }
    if isinstance(value, list):
        return [redact(v) for v in value]
    return value


def safe_url(url: str) -> str:
    parts = urlsplit(url)
    host = parts.hostname or ""
    if parts.port:
        host += f":{parts.port}"
    query = sorted(
        (k, "[REDACTED]" if k.lower().replace("-", "_") in SECRET_KEYS else v)
        for k, v in parse_qsl(parts.query, keep_blank_values=True)
    )
    return urlunsplit((parts.scheme, host, parts.path, urlencode(query), ""))


def decode_body(body: bytes) -> Any:
    if not body:
        return None
    return redact(json.loads(body))


class Recorder:
    def __init__(self, policy: CapturePolicy | None = None) -> None:
        self.policy = policy or CapturePolicy()
        self.started = time.perf_counter()
        self.actions: list[Action] = []
        self.dependencies: list[Dependency] = []
        self.limitations: list[str] = []
        self.requires: dict[str, list[str]] = {}
        self.active_actions = 0
        self.controlled_values: list[ControlledValue] = []
        self.payload_bytes = 0

    def add_action(self, action: Action) -> None:
        size = len(canonical(action.model_dump()).encode())
        if self.payload_bytes + size > 4 * 1024 * 1024:
            self.incomplete("capture buffer limit reached")
            return
        self.payload_bytes += size
        self.actions.append(action)

    def add_dependency(self, dependency: Dependency) -> None:
        size = len(canonical(dependency.model_dump()).encode())
        if (
            self.payload_bytes + size > 4 * 1024 * 1024
            or len(self.dependencies) >= self.policy.max_dependencies
        ):
            self.incomplete("capture buffer limit reached")
            return
        self.payload_bytes += size
        self.dependencies.append(dependency)

    async def upload(
        self,
        client: httpx.AsyncClient,
        *,
        project: str,
        revision: str,
        predicate: Predicate,
        fixture: str = "checkout-v1",
        controls_enabled: bool = False,
    ) -> str:
        if client.base_url.host not in {"127.0.0.1", "localhost", "::1", "testserver"}:
            raise ValueError("capture upload requires an explicitly local Timeglass API")
        response = await client.post(
            "/api/v1/captures",
            json={
                "project": project,
                "revision": revision,
                "fixture": fixture,
                "policy": self.policy.model_dump(),
            },
        )
        response.raise_for_status()
        capture_id = response.json()["id"]
        valid_scopes = {action.id for action in self.actions}
        batch = {
            "ingestion_id": identifier(),
            "actions": [action.model_dump() for action in self.actions],
            "dependencies": [
                dependency.model_dump()
                for dependency in self.dependencies
                if dependency.scope in valid_scopes
            ],
            "controlled_values": [
                value.model_dump() for value in self.controlled_values if value.scope in valid_scopes
            ],
        }
        if len(canonical(batch).encode()) > 8 * 1024 * 1024:
            raise ValueError("capture exceeds upload limit")
        result = await client.post(f"/api/v1/captures/{capture_id}/events", json=batch)
        result.raise_for_status()
        result = await client.post(
            f"/api/v1/captures/{capture_id}/complete",
            json={
                "predicate": predicate.model_dump(),
                "controls_enabled": controls_enabled,
                "limitations": self.limitations,
            },
        )
        result.raise_for_status()
        return str(capture_id)

    def incomplete(self, message: str) -> None:
        if message not in self.limitations and len(self.limitations) < 100:
            self.limitations.append(message)

    def body(self, body: bytes) -> Any:
        if len(body) > self.policy.max_body_bytes:
            self.incomplete("body exceeds capture limit")
            return None
        try:
            return self.policy.redact(decode_body(body))
        except (ValueError, UnicodeDecodeError, RecursionError):
            self.incomplete("only buffered JSON bodies are supported")
            return None


class RecordingTransport(httpx.AsyncBaseTransport):
    def __init__(self, recorder: Recorder, inner: httpx.AsyncBaseTransport) -> None:
        self.recorder = recorder
        self.inner = inner

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        scope = scope_id.get()
        if scope is None:
            self.recorder.incomplete("dependency outside a recorded action")
            return await self.inner.handle_async_request(request)
        try:
            body = self.recorder.body(request.content)
        except httpx.RequestNotRead:
            self.recorder.incomplete("streaming dependency request bodies are unsupported")
            body = None
        if len(self.recorder.dependencies) >= self.recorder.policy.max_dependencies:
            self.recorder.incomplete("dependency capture limit reached")
            return await self.inner.handle_async_request(request)
        dep = {"scope": scope, "method": request.method, "url": safe_url(str(request.url)), "body": body}
        try:
            response = await self.inner.handle_async_request(request)
            assert isinstance(response.stream, httpx.AsyncByteStream)
            return httpx.Response(
                response.status_code,
                headers=response.headers,
                stream=CaptureStream(response.stream, self.recorder, dep, response.status_code),
                request=request,
            )
        except httpx.TimeoutException:
            self.recorder.add_dependency(Dependency(**dep, error="timeout"))
            raise
        except httpx.ConnectError:
            self.recorder.add_dependency(Dependency(**dep, error="connect_error"))
            raise

    async def aclose(self) -> None:
        await self.inner.aclose()


class CaptureStream(httpx.AsyncByteStream):
    """Tee a dependency stream without truncating or buffering its delivered content."""

    def __init__(
        self, inner: httpx.AsyncByteStream, recorder: Recorder, dep: dict[str, Any], status: int
    ) -> None:
        self.inner, self.recorder, self.dep, self.status = inner, recorder, dep, status
        self.completed = False

    async def __aiter__(self) -> AsyncIterator[bytes]:
        body = bytearray()
        exceeded = False
        try:
            async for chunk in self.inner:
                if not exceeded and len(body) + len(chunk) <= self.recorder.policy.max_body_bytes:
                    body.extend(chunk)
                else:
                    exceeded = True
                    self.recorder.incomplete("dependency response exceeds capture limit")
                yield chunk
        except httpx.TimeoutException:
            self.recorder.add_dependency(Dependency(**self.dep, error="timeout"))
            self.completed = True
            raise
        if exceeded:
            result = Response(status=self.status)
        else:
            result = Response(status=self.status, body=self.recorder.body(bytes(body)))
        self.recorder.add_dependency(Dependency(**self.dep, response=result))
        self.completed = True

    async def aclose(self) -> None:
        if not self.completed:
            self.recorder.incomplete("dependency response was not fully consumed")
        await self.inner.aclose()


ASGIMessage = MutableMapping[str, Any]
Receive = Callable[[], Awaitable[ASGIMessage]]
Send = Callable[[ASGIMessage], Awaitable[None]]
ASGIApp = Callable[[ASGIMessage, Receive, Send], Awaitable[None]]


class CaptureMiddleware:
    def __init__(self, app: ASGIApp, recorder: Recorder) -> None:
        self.app = app
        self.recorder = recorder

    async def __call__(self, scope: ASGIMessage, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        headers = {k.decode("latin1").lower(): v.decode("latin1") for k, v in scope["headers"]}
        action_id = headers.get("x-timeglass-action", identifier())
        if not re.fullmatch(r"[a-zA-Z0-9_-]{1,80}", action_id) or any(
            a.id == action_id for a in self.recorder.actions
        ):
            self.recorder.incomplete("invalid or duplicate supplied action id")
            action_id = identifier()
        token = scope_id.set(action_id)
        from timeglass.controls import ValueTape, active_tape

        tape_token = active_tape.set(
            ValueTape(self.recorder.controlled_values, on_incomplete=self.recorder.incomplete)
        )
        started = time.perf_counter()
        if started - self.recorder.started > self.recorder.policy.max_duration_seconds:
            self.recorder.incomplete("capture session duration limit exceeded")
        self.recorder.active_actions += 1
        if self.recorder.active_actions > 1:
            self.recorder.incomplete("overlapping top-level actions are unsupported")
        request_body = bytearray()
        response_body = bytearray()
        status = 500
        completed = False
        exception: ExceptionEvidence | None = None

        def append_bounded(target: bytearray, chunk: bytes) -> None:
            if len(target) + len(chunk) <= self.recorder.policy.max_body_bytes:
                target.extend(chunk)
            else:
                self.recorder.incomplete("ASGI body exceeds capture limit")

        async def wrapped_receive() -> ASGIMessage:
            message = await receive()
            if message["type"] == "http.request":
                append_bounded(request_body, message.get("body", b""))
            elif message["type"] == "http.disconnect":
                self.recorder.incomplete("request disconnected")
            return message

        async def wrapped_send(message: ASGIMessage) -> None:
            nonlocal status, completed
            if message["type"] == "http.response.start":
                status = message["status"]
            elif message["type"] == "http.response.body":
                append_bounded(response_body, message.get("body", b""))
                completed = not message.get("more_body", False)
            await send(message)

        try:
            await self.app(scope, wrapped_receive, wrapped_send)
        except Exception as exc:
            exception = exception_signature(exc)
            raise
        finally:
            scope_id.reset(token)
            active_tape.reset(tape_token)
            self.recorder.active_actions -= 1
            if not completed and exception is None:
                self.recorder.incomplete("response was not fully captured")
            if len(self.recorder.actions) >= self.recorder.policy.max_actions:
                self.recorder.incomplete("action capture limit reached")
            else:
                path = scope["path"]
                if scope.get("query_string"):
                    path += "?" + scope["query_string"].decode("latin1")
                span = trace.get_current_span().get_span_context()
                try:
                    self.recorder.add_action(
                        Action(
                            id=action_id,
                            request=Request(
                                method=scope["method"],
                                path=safe_url(path),
                                headers=self.recorder.policy.redact(
                                    {
                                        k: v
                                        for k, v in headers.items()
                                        if k in self.recorder.policy.allowed_headers
                                        and k.replace("-", "_") not in SECRET_KEYS
                                    }
                                ),
                                body=self.recorder.body(bytes(request_body)),
                            ),
                            response=Response(status=status, body=None if exception else self.recorder.body(bytes(response_body))),
                            exception=exception,
                            requires=self.recorder.requires.get(action_id, []),
                            trace_id=f"{span.trace_id:032x}" if span.is_valid else None,
                            duration_ms=(time.perf_counter() - started) * 1000,
                            elapsed_ms=(started - self.recorder.started) * 1000,
                        )
                    )
                except (ValidationError, ValueError):
                    self.recorder.incomplete("unsupported request metadata; action omitted")
