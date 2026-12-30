"""Strict sequential replay; no live network transport exists on this path."""

import inspect
import time
from collections.abc import Callable
from typing import Any

import httpx

from timeglass.controls import InputDivergence, ValueTape, active_tape
from timeglass.demo import checkout
from timeglass.fixtures import fixture_state
from timeglass.models import Capsule, Outcome, ReplayResult, Response, exception_signature
from timeglass.projects import application as trusted_application
from timeglass.projects import registered
from timeglass.sdk import ASGIApp, decode_body, safe_url, scope_id


class Divergence(Exception):
    pass


def json_value(body: Any, path: str) -> tuple[bool, Any]:
    """Literal keys retain precedence; nested fields support JSON Pointer and dotted paths."""
    if isinstance(body, dict) and path in body:
        return True, body[path]
    parts = [part.replace("~1", "/").replace("~0", "~") for part in path[1:].split("/")] if path.startswith("/") else path.split(".")
    value = body
    for part in parts:
        if isinstance(value, dict) and part in value:
            value = value[part]
        elif isinstance(value, list) and part.isdecimal() and int(part) < len(value):
            value = value[int(part)]
        else:
            return False, None
    return True, value


class PlaybackTransport(httpx.AsyncBaseTransport):
    def __init__(self, capsule: Capsule) -> None:
        self.dependencies = capsule.dependencies
        self.consumed: set[str] = set()

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        scope = scope_id.get()
        candidates = [d for d in self.dependencies if d.scope == scope and d.id not in self.consumed]
        if not candidates:
            raise Divergence(
                f"unrecorded dependency in action {scope}: {request.method} {safe_url(str(request.url))}"
            )
        expected = candidates[0]
        try:
            body = decode_body(await request.aread())
        except (ValueError, UnicodeDecodeError) as exc:
            raise Divergence("unsupported dependency body") from exc
        if (expected.method, expected.url, expected.body) != (
            request.method,
            safe_url(str(request.url)),
            body,
        ):
            raise Divergence(f"dependency mismatch for action {scope}, recording {expected.id}")
        self.consumed.add(expected.id)
        if expected.error == "timeout":
            raise httpx.ReadTimeout("recorded timeout", request=request)
        if expected.error == "connect_error":
            raise httpx.ConnectError("recorded connection error", request=request)
        assert expected.response is not None
        return httpx.Response(expected.response.status, json=expected.response.body, request=request)


async def replay(
    capsule: Capsule, *, fixed: bool = False, fixture_database_url: str | None = None
) -> ReplayResult:
    project = (
        registered(capsule.fixture)
        if capsule.fixture not in {"checkout-v1", "timeout-v1", "inventory-v1"}
        else None
    )
    if capsule.fixture not in {"checkout-v1", "timeout-v1", "inventory-v1"} and project is None:
        return ReplayResult(
            outcome="invalid_scenario",
            diagnostics=["fixture is not registered in trusted local configuration"],
        )
    started = time.perf_counter()
    tape = ValueTape(capsule.controlled_values, playback=True)
    tape_token = active_tape.set(tape)
    try:
        transport = PlaybackTransport(capsule)
        if project:
            with trusted_application(
                project, transport, fixed=fixed, controlled=capsule.controls_enabled
            ) as app:
                result = await _replay(capsule, fixed=fixed, app=app, transport=transport)
        else:
            with fixture_state(fixture_database_url) as state:
                app = checkout(
                    transport,
                    fixed=fixed,
                    state=state,
                    defect={"checkout-v1": "duplicate", "timeout-v1": "timeout", "inventory-v1": "inventory"}[
                        capsule.fixture
                    ],
                    controlled=capsule.controls_enabled,
                )
                result = await _replay(capsule, fixed=fixed, app=app, transport=transport)
        if len(tape.used) != len(tape.values) and not fixed and result.outcome in {"same_failure", "passed"}:
            result.outcome = "inconclusive"
            result.diagnostics.append("unused controlled input values")
        result.duration_ms = (time.perf_counter() - started) * 1000
        result.controlled_inputs = sorted({value.kind for value in tape.values})
        for dependency in capsule.dependencies:
            if dependency.id in transport.consumed:
                result.used.setdefault(dependency.scope, []).append(dependency.id)
        for action in capsule.actions:
            observed = result.responses.get(action.id)
            if observed and observed != action.response:
                result.differences.append(
                    {
                        "action_id": action.id,
                        "recorded": action.response.model_dump(),
                        "replayed": observed.model_dump(),
                    }
                )
        return result
    finally:
        active_tape.reset(tape_token)


async def _replay(
    capsule: Capsule, *, fixed: bool, app: ASGIApp, transport: PlaybackTransport
) -> ReplayResult:
    if not capsule.complete:
        return ReplayResult(
            outcome="inconclusive", diagnostics=["capture is incomplete", *capsule.limitations]
        )
    responses: dict[str, Response] = {}
    predicate = capsule.predicate
    assertion_found = False
    assertion_value: Any = None
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://fixture"
        ) as client:
            for action in capsule.actions:
                token = scope_id.set(action.id)
                try:
                    try:
                        response = await client.request(
                            action.request.method,
                            action.request.path,
                            headers=action.request.headers,
                            **({"json": action.request.body} if action.request.body is not None else {}),
                        )
                    except (Divergence, InputDivergence):
                        raise
                    except Exception as exc:
                        signature = exception_signature(exc)
                        if predicate.kind != "exception" or action.id != predicate.action_id:
                            return ReplayResult(outcome="different_failure", responses=responses, diagnostics=[signature.type_name], consumed=len(transport.consumed))
                        pending = [dep for dep in capsule.dependencies if dep.id not in transport.consumed]
                        outcome: Outcome = "inconclusive" if pending and not fixed else "same_failure" if signature.model_dump() == predicate.equals else "different_failure"
                        return ReplayResult(outcome=outcome, responses=responses, diagnostics=[signature.type_name, *signature.frames], consumed=len(transport.consumed))
                    responses[action.id] = Response(
                        status=response.status_code, body=decode_body(response.content)
                    )
                    if action.id == predicate.action_id and predicate.kind == "fixture":
                        assertions = getattr(getattr(app, "state", None), "timeglass_assertions", {})
                        callback = assertions.get(predicate.field) if isinstance(assertions, dict) else None
                        if not callable(callback):
                            return ReplayResult(outcome="invalid_scenario", responses=responses, diagnostics=["named assertion is not registered by the trusted fixture"], consumed=len(transport.consumed))
                        assertion_value = callback()
                        if inspect.isawaitable(assertion_value):
                            assertion_value = await assertion_value
                        assertion_found = True
                finally:
                    scope_id.reset(token)
    except (Divergence, InputDivergence) as exc:
        return ReplayResult(
            outcome="inconclusive",
            responses=responses,
            diagnostics=[str(exc)],
            consumed=len(transport.consumed),
        )
    except (httpx.HTTPError, ValueError) as exc:
        return ReplayResult(
            outcome="different_failure",
            responses=responses,
            diagnostics=[type(exc).__name__],
            consumed=len(transport.consumed),
        )
    remaining = [d.id for d in capsule.dependencies if d.id not in transport.consumed]
    observed = responses[predicate.action_id]
    found, value = (assertion_found, assertion_value) if predicate.kind == "fixture" else json_value(observed.body, predicate.field)
    valid_response = observed.status == predicate.status and found
    target = predicate.kind != "exception" and valid_response and value == predicate.equals
    healthy = valid_response and value == predicate.healthy_equals
    # Fixed versions may legitimately stop calling dependencies. Original replay requires full consumption.
    if remaining and not fixed:
        return ReplayResult(
            outcome="inconclusive",
            responses=responses,
            diagnostics=[f"unused required interactions: {len(remaining)}"],
            consumed=len(transport.consumed),
        )
    return ReplayResult(
        outcome="same_failure" if target else "passed" if healthy else "different_failure",
        responses=responses,
        diagnostics=[f"unused interactions after revision change: {len(remaining)}"] if remaining else [],
        consumed=len(transport.consumed),
    )


ReplayCallable = Callable[..., object]
