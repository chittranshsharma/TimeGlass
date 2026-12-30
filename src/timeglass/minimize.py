"""Resumable reduction with explicit prerequisites and failure identity."""

import copy
import time
from collections.abc import Awaitable, Callable, Iterator
from typing import Any, Literal

from pydantic import Field

from timeglass.models import (
    Capsule,
    Check,
    Contract,
    Outcome,
    Reason,
    Reduction,
    ReplayResult,
    canonical,
    digest,
)
from timeglass.replay import replay

Runner = Callable[[Capsule], Awaitable[ReplayResult]]
Checkpoint = Callable[[dict[str, Any]], Awaitable[None]]


class StaleCheckpoint(ValueError):
    """Saved progress that no longer matches how the checks would run now."""


class ReductionState(Contract):
    input_hash: str
    current: Capsule
    attempts: int = 0
    checks: list[Outcome] = Field(default_factory=list)
    trail: list[Check] = Field(default_factory=list)
    cache: dict[str, Outcome] = Field(default_factory=dict)
    baseline: list[Outcome] = Field(default_factory=list)
    final: list[Outcome] = Field(default_factory=list)
    stage: Literal["baseline", "requests", "payload", "final", "done"] = "baseline"
    granularity: int = 2
    reason: Reason = "locally_reduced"


def body_bytes(value: Capsule) -> int:
    return len(canonical([action.request.model_dump() for action in value.actions]).encode())


def index_ranges(indexes: list[int]) -> list[tuple[int, int]]:
    ranges: list[tuple[int, int]] = []
    for index in indexes:
        if ranges and ranges[-1][1] == index - 1:
            ranges[-1] = (ranges[-1][0], index)
        else:
            ranges.append((index, index))
    return ranges


def candidate(capsule: Capsule, keep: set[str]) -> Capsule | None:
    if capsule.predicate.action_id not in keep:
        return None
    actions = [action for action in capsule.actions if action.id in keep]
    if any(not set(action.requires).issubset(keep) for action in actions):
        return None
    return Capsule.model_validate(
        {
            **capsule.model_dump(),
            "actions": actions,
            "dependencies": [d for d in capsule.dependencies if d.scope in keep],
            "controlled_values": [value for value in capsule.controlled_values if value.scope in keep],
        }
    )


def simpler_json(value: Any, immutable: set[str], depth: int = 0) -> Iterator[Any]:
    if depth > 8:
        return
    if isinstance(value, dict):
        for key in list(value):
            if key in immutable or key.endswith("_id"):
                continue
            yield {k: v for k, v in value.items() if k != key}
            for simpler in simpler_json(value[key], immutable, depth + 1):
                yield {**value, key: simpler}
    elif isinstance(value, list) and value:
        yield []
        if len(value) > 1:
            yield value[: len(value) // 2]
    elif isinstance(value, str) and value:
        yield ""
    elif isinstance(value, bool) and value:
        yield False
    elif isinstance(value, (int, float)) and value != 0:
        yield 0


async def minimize(
    capsule: Capsule,
    *,
    budget: int = 100,
    runner: Runner = replay,
    checkpoint: dict[str, Any] | None = None,
    on_checkpoint: Checkpoint | None = None,
    simplify_payloads: bool = True,
    context: str = "native-v2",
) -> Reduction:
    if not 6 <= budget <= 1000:
        raise ValueError("budget must be between 6 and 1000 (includes baseline and final checks)")
    input_hash = digest(
        {
            "capsule": capsule.model_dump(),
            "budget": budget,
            "simplify": simplify_payloads,
            "context": context,
            "algorithm": 2,
        }
    )
    state = (
        ReductionState.model_validate(checkpoint)
        if checkpoint
        else ReductionState(input_hash=input_hash, current=capsule.model_copy(deep=True))
    )
    if state.input_hash != input_hash:
        raise StaleCheckpoint("checkpoint belongs to a different scenario, budget, or execution context")

    async def save() -> None:
        if on_checkpoint:
            await on_checkpoint(state.model_dump())

    positions = {action.id: index for index, action in enumerate(capsule.actions)}

    async def evaluate(trial: Capsule) -> Outcome:
        assert state.stage != "done"
        # Reserve attempts before execution so a crashed worker cannot reset the budget.
        state.attempts += 1
        await save()
        started = time.perf_counter()
        result = await runner(trial)
        state.checks.append(result.outcome)
        state.trail.append(
            Check(
                number=state.attempts,
                stage=state.stage,
                steps=index_ranges([positions[action.id] for action in trial.actions]),
                bytes=body_bytes(trial),
                outcome=result.outcome,
                ms=(time.perf_counter() - started) * 1000,
            )
        )
        return result.outcome

    if state.stage == "baseline":
        while len(state.baseline) < 3 and state.attempts < budget - 3:
            state.baseline.append(await evaluate(capsule))
            await save()
        if len(state.baseline) != 3 or any(item != "same_failure" for item in state.baseline):
            state.reason, state.stage = "unstable_baseline", "done"
        else:
            state.stage = "requests"
        await save()

    async def accept(trial: Capsule) -> bool:
        fingerprint = digest(trial.model_dump())
        if fingerprint not in state.cache:
            state.cache[fingerprint] = await evaluate(trial)
        accepted = state.cache[fingerprint] == "same_failure"
        if accepted:
            state.current = trial
        await save()
        return accepted

    while state.stage == "requests":
        removable = [a.id for a in state.current.actions if a.id != capsule.predicate.action_id]
        if not removable:
            state.stage = "payload"
            break
        size = max(1, (len(removable) + state.granularity - 1) // state.granularity)
        changed = False
        for start in range(0, len(removable), size):
            if state.attempts >= budget - 3:
                state.reason, state.stage = "budget_exhausted", "final"
                break
            keep = {a.id for a in state.current.actions} - set(removable[start : start + size])
            trial = candidate(state.current, keep)
            if trial and await accept(trial):
                changed = True
                state.granularity = max(2, state.granularity - 1)
                break
        if state.stage != "requests":
            break
        if not changed:
            if state.granularity >= len(removable):
                state.stage = "payload"
            else:
                state.granularity = min(len(removable), state.granularity * 2)
        await save()

    while state.stage == "payload":
        if not simplify_payloads:
            state.stage = "final"
            break
        changed = False
        for index, action in enumerate(state.current.actions):
            for body in simpler_json(action.request.body, set(capsule.immutable_fields)):
                if state.attempts >= budget - 3:
                    state.reason, state.stage = "budget_exhausted", "final"
                    break
                trial = state.current.model_copy(deep=True)
                trial.actions[index].request.body = copy.deepcopy(body)
                if await accept(trial):
                    changed = True
                    break
            if changed or state.stage != "payload":
                break
        if not changed and state.stage == "payload":
            state.stage = "final"
        await save()

    if state.stage == "final":
        while len(state.final) < 3 and state.attempts < budget:
            state.final.append(await evaluate(state.current))
            await save()
        if len(state.final) != 3 or any(outcome != "same_failure" for outcome in state.final):
            state.reason = "validation_failed"
        state.stage = "done"
        await save()

    return Reduction(
        capsule=state.current,
        attempts=state.attempts,
        original_actions=len(capsule.actions),
        reduced_actions=len(state.current.actions),
        reason=state.reason,
        checks=state.checks,
        trail=state.trail,
        original_bytes=body_bytes(capsule),
        reduced_bytes=body_bytes(state.current),
    )
