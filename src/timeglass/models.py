"""Versioned capsule contracts. Importing a capsule never executes code."""

from __future__ import annotations

import hashlib
import json
from typing import Annotated, Any, Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, model_validator

JsonObject = dict[str, Any]
Outcome = Literal["same_failure", "different_failure", "passed", "invalid_scenario", "inconclusive"]


def identifier() -> str:
    return uuid4().hex


def canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


def digest(value: Any) -> str:
    return hashlib.sha256(canonical(value).encode()).hexdigest()


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Request(Contract):
    method: Literal["GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"]
    path: str = Field(max_length=4096)
    headers: dict[str, str] = Field(default_factory=dict, max_length=100)
    body: Any = None

    @model_validator(mode="after")
    def local_path(self) -> Request:
        if not self.path.startswith("/") or self.path.startswith("//") or "\\" in self.path:
            raise ValueError("request path must be relative to the configured application origin")
        return self


class Response(Contract):
    status: int = Field(ge=100, le=599)
    body: Any = None


class Dependency(Contract):
    id: str = Field(default_factory=identifier, pattern=r"^[a-zA-Z0-9_-]{1,80}$")
    scope: str
    method: str
    url: str = Field(max_length=4096)
    body: Any = None
    response: Response | None = None
    error: Literal["timeout", "connect_error"] | None = None

    @model_validator(mode="after")
    def exactly_one_result(self) -> Dependency:
        if (self.response is None) == (self.error is None):
            raise ValueError("dependency must contain exactly one response or supported error")
        return self


class ExceptionEvidence(Contract):
    type_name: str = Field(min_length=1, max_length=300)
    frames: list[str] = Field(min_length=1, max_length=20)


def exception_signature(exc: BaseException) -> ExceptionEvidence:
    """Stable application frames only: no host paths, line numbers, locals or messages."""
    frames = []
    cursor = exc.__traceback__
    while cursor:
        module = str(cursor.tb_frame.f_globals.get("__name__", "unknown"))
        if not module.startswith(("fastapi", "starlette", "httpx", "anyio", "asyncio", "timeglass.sdk", "timeglass.replay")):
            frames.append(f"{module}:{cursor.tb_frame.f_code.co_qualname}")
        cursor = cursor.tb_next
    return ExceptionEvidence(type_name=f"{type(exc).__module__}.{type(exc).__qualname__}", frames=frames[-20:] or ["unknown:application"])


class Action(Contract):
    id: str = Field(default_factory=identifier, pattern=r"^[a-zA-Z0-9_-]{1,80}$")
    request: Request
    response: Response
    requires: list[str] = Field(default_factory=list, max_length=1000)
    trace_id: str | None = None
    duration_ms: float | None = Field(default=None, ge=0)
    elapsed_ms: float | None = Field(default=None, ge=0)
    exception: ExceptionEvidence | None = None


class ControlledValue(Contract):
    scope: str
    kind: Literal["clock", "uuid"]
    value: str = Field(max_length=100)


class Predicate(Contract):
    kind: Literal["response", "exception", "fixture"] = "response"
    action_id: str
    status: int = Field(ge=100, le=599)
    # A JSON field distinguishes this defect from an unrelated HTTP 500.
    field: str = Field(min_length=1, max_length=100)
    equals: Any
    healthy_equals: Any = None

    @model_validator(mode="after")
    def valid_exception(self) -> Predicate:
        if self.kind == "exception":
            ExceptionEvidence.model_validate(self.equals)
        return self


class Capsule(Contract):
    schema_version: Literal[1] = 1
    id: str = Field(default_factory=identifier, pattern=r"^[a-zA-Z0-9_-]{1,80}$")
    project: str = Field(min_length=1, max_length=120)
    revision: str = Field(max_length=200)
    fixture: str = Field(default="checkout-v1", pattern=r"^[a-zA-Z0-9_-]{1,80}$")
    actions: list[Action] = Field(min_length=1, max_length=1000)
    dependencies: list[Dependency] = Field(default_factory=list, max_length=10000)
    predicate: Predicate
    complete: bool = True
    limitations: list[str] = Field(default_factory=list, max_length=100)
    redaction_version: Literal[1] = 1
    controlled_values: list[ControlledValue] = Field(default_factory=list, max_length=10000)
    controls_enabled: bool = False
    captured_at: str = ""
    runtime: dict[str, str] = Field(default_factory=dict, max_length=30)
    immutable_fields: list[str] = Field(default_factory=lambda: ["id", "event_id", "order_id"])

    @model_validator(mode="after")
    def consistent_graph(self) -> Capsule:
        seen: set[str] = set()
        for action in self.actions:
            if action.id in seen:
                raise ValueError("duplicate action id")
            if action.id in action.requires or not set(action.requires).issubset(seen):
                raise ValueError("prerequisites must refer to earlier actions")
            seen.add(action.id)
        if self.predicate.action_id not in seen:
            raise ValueError("predicate action is missing")
        if any(dep.scope not in seen for dep in self.dependencies):
            raise ValueError("dependency scope is missing")
        if any(value.scope not in seen for value in self.controlled_values):
            raise ValueError("controlled value scope is missing")
        ids = [dep.id for dep in self.dependencies]
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate dependency id")
        return self


class ReplayResult(Contract):
    outcome: Outcome
    responses: dict[str, Response] = Field(default_factory=dict)
    diagnostics: list[str] = Field(default_factory=list)
    consumed: int = 0
    execution: str = "native"
    duration_ms: float = 0
    controlled_inputs: list[str] = Field(default_factory=list)
    differences: list[dict[str, Any]] = Field(default_factory=list)
    # Step ID to the recorded replies it consumed, in recorded order.
    used: dict[str, list[str]] = Field(default_factory=dict)


Reason = Literal["locally_reduced", "budget_exhausted", "unstable_baseline", "validation_failed"]
UNCONFIRMED: frozenset[Reason] = frozenset({"unstable_baseline", "validation_failed"})


class Check(Contract):
    """One observed reduction check. A check interrupted by a crash leaves a gap in the numbers."""

    number: int
    stage: Literal["baseline", "requests", "payload", "final"]
    # Inclusive index ranges into the original recording; compact even for 1,000 steps.
    steps: list[tuple[int, int]]
    bytes: int
    outcome: Outcome
    ms: float


class Reduction(Contract):
    capsule: Capsule
    attempts: int
    original_actions: int
    reduced_actions: int
    reason: Reason
    checks: list[Outcome]
    trail: list[Check] = Field(default_factory=list)
    original_bytes: int = 0
    reduced_bytes: int = 0


PositiveBudget = Annotated[int, Field(ge=1, le=1000)]
