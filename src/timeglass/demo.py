"""Trusted checkout-v1 feasibility fixture; in-memory state is reset per app instance."""

import platform
from datetime import UTC, datetime
from typing import Any, Literal

import httpx
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from timeglass import __version__
from timeglass.controls import controlled_now, controlled_uuid
from timeglass.fixtures import CheckoutState, MemoryState
from timeglass.models import Capsule, Predicate
from timeglass.sdk import CaptureMiddleware, Recorder, RecordingTransport


class Payment(BaseModel):
    model_config = ConfigDict(extra="forbid")
    event_id: str
    order_id: str
    metadata: dict[str, Any] = Field(default_factory=dict)


class Reservation(BaseModel):
    event_id: str
    quantity: int = Field(ge=1, le=10)


def checkout(
    transport: httpx.AsyncBaseTransport,
    *,
    fixed: bool = False,
    state: CheckoutState | None = None,
    defect: str = "duplicate",
    controlled: bool = False,
) -> FastAPI:
    app = FastAPI()
    fixture = state or MemoryState()

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/webhook")
    async def webhook(payment: Payment) -> dict[str, object]:
        if fixed and fixture.seen(payment.event_id):
            return {"accepted": True, "duplicate_ignored": True}
        async with httpx.AsyncClient(transport=transport) as client:
            result = await client.post("https://payment.invalid/verify", json={"event_id": payment.event_id})
            result.raise_for_status()
        fixture.record(payment.event_id, payment.order_id)
        return {
            "accepted": True,
            **(
                {"processed_at": controlled_now().isoformat(), "receipt": str(controlled_uuid())}
                if controlled
                else {}
            ),
        }

    @app.post("/charge")
    async def charge(payment: Payment) -> dict[str, object]:
        for _ in range(2):
            if not fixed:
                fixture.record(payment.event_id, payment.order_id)
            try:
                async with httpx.AsyncClient(transport=transport) as client:
                    response = await client.post(
                        "https://payment.invalid/verify", json={"event_id": payment.event_id}
                    )
                    response.raise_for_status()
                if fixed:
                    fixture.record(payment.event_id, payment.order_id)
                break
            except httpx.ReadTimeout:
                continue
        return {"accepted": True}

    @app.post("/reserve")
    async def reserve(reservation: Reservation) -> Any:
        if fixed and reservation.quantity > 5 - fixture.count("stock"):
            return JSONResponse({"error": "insufficient_stock"}, status_code=409)
        for _ in range(reservation.quantity):
            fixture.record(reservation.event_id, "stock")
        return {"accepted": True}

    @app.get("/audit")
    async def audit() -> dict[str, object]:
        if defect == "inventory":
            remaining = 5 - fixture.count("stock")
            return {"violation": "negative_stock" if remaining < 0 else None, "remaining": remaining}
        duplicates = fixture.duplicates()
        return {"violation": "duplicate_order" if duplicates else None, "orders": duplicates}

    # Named read-only assertions; capsules select a name, never supply executable SQL/code.
    app.state.timeglass_assertions = {
        "duplicate_order_count": lambda: len(fixture.duplicates()),
        "remaining_stock": lambda: 5 - fixture.count("stock"),
    }
    return app


async def capture_demo(defect: Literal["duplicate", "timeout", "inventory"] = "duplicate") -> Capsule:
    recorder = Recorder()
    dependency_calls = 0

    def dependency(request: httpx.Request) -> httpx.Response:
        nonlocal dependency_calls
        dependency_calls += 1
        if defect == "timeout" and dependency_calls == 1:
            raise httpx.ReadTimeout("simulated fixture timeout", request=request)
        return httpx.Response(200, json={"verified": True})

    upstream = httpx.MockTransport(dependency)
    app = checkout(RecordingTransport(recorder, upstream), defect=defect, controlled=True)
    wrapped = CaptureMiddleware(app, recorder)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=wrapped), base_url="http://fixture"
    ) as client:
        for index in range(5):
            await client.get("/health", headers={"x-timeglass-action": f"noise-{index}"})
        if defect == "inventory":
            for name in ["first", "duplicate"]:
                await client.post(
                    "/reserve", json={"event_id": name, "quantity": 3}, headers={"x-timeglass-action": name}
                )
        else:
            for name in ["first"] if defect == "timeout" else ["first", "duplicate"]:
                await client.post(
                    "/charge" if defect == "timeout" else "/webhook",
                    json={
                        "event_id": "evt-1",
                        "order_id": "order-1",
                        "metadata": {"campaign": "demo", "debug": True},
                    },
                    headers={"x-timeglass-action": name},
                )
        await client.get("/audit", headers={"x-timeglass-action": "audit"})
    return Capsule(
        project={
            "duplicate": "checkout-demo",
            "timeout": "payment-retry",
            "inventory": "inventory-consistency",
        }[defect],
        fixture={"duplicate": "checkout-v1", "timeout": "timeout-v1", "inventory": "inventory-v1"}[defect],
        revision="faulty-v1",
        actions=recorder.actions,
        dependencies=recorder.dependencies,
        predicate=Predicate(
            action_id="audit",
            status=200,
            field="violation",
            equals="negative_stock" if defect == "inventory" else "duplicate_order",
        ),
        complete=not recorder.limitations,
        limitations=recorder.limitations,
        controlled_values=recorder.controlled_values,
        controls_enabled=True,
        captured_at=datetime.now(UTC).isoformat(),
        runtime={"python": platform.python_version(), "sdk": __version__, "fixture_adapter": "1"},
    )
