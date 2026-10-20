"""Opt-in clock/UUID hooks. No global monkeypatching or scheduling claims."""

from collections.abc import Callable
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import Literal
from uuid import UUID, uuid4

from timeglass.models import ControlledValue

active_tape: ContextVar["ValueTape | None"] = ContextVar("timeglass_value_tape", default=None)


class InputDivergence(Exception):
    pass


class ValueTape:
    def __init__(
        self,
        values: list[ControlledValue],
        *,
        playback: bool = False,
        on_incomplete: Callable[[str], None] | None = None,
    ) -> None:
        self.values = values
        self.playback = playback
        self.used: set[int] = set()
        self.on_incomplete = on_incomplete

    def value(self, kind: Literal["clock", "uuid"]) -> str:
        from timeglass.sdk import scope_id

        scope = scope_id.get()
        if scope is None:
            raise InputDivergence("controlled input used outside a recorded action")
        if self.playback:
            candidates = [
                (index, value)
                for index, value in enumerate(self.values)
                if index not in self.used and value.scope == scope
            ]
            if not candidates or candidates[0][1].kind != kind:
                raise InputDivergence(f"missing or out-of-order {kind} recording in {scope}")
            index, entry = candidates[0]
            self.used.add(index)
            return entry.value
        if len(self.values) >= 10000:
            if self.on_incomplete:
                self.on_incomplete("controlled input recording limit exceeded")
                return datetime.now(UTC).isoformat() if kind == "clock" else str(uuid4())
            raise InputDivergence("controlled input recording limit exceeded")
        value = datetime.now(UTC).isoformat() if kind == "clock" else str(uuid4())
        self.values.append(ControlledValue(scope=scope, kind=kind, value=value))
        return value


def controlled_now() -> datetime:
    tape = active_tape.get()
    return datetime.fromisoformat(tape.value("clock")) if tape else datetime.now(UTC)


def controlled_uuid() -> UUID:
    tape = active_tape.get()
    return UUID(tape.value("uuid")) if tape else uuid4()
