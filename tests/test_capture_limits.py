import json

import httpx

from timeglass.sdk import MAX_BODY, CaptureMiddleware, Recorder, RecordingTransport, scope_id


async def test_large_dependency_is_delivered_unchanged_but_capture_incomplete() -> None:
    payload = {"data": "x" * (MAX_BODY + 1)}
    recorder = Recorder()
    inner = httpx.MockTransport(lambda request: httpx.Response(200, json=payload))
    token = scope_id.set("large")
    try:
        async with httpx.AsyncClient(transport=RecordingTransport(recorder, inner)) as client:
            response = await client.get("https://fixture.invalid/large")
    finally:
        scope_id.reset(token)
    assert response.json() == payload
    assert recorder.limitations == ["dependency response exceeds capture limit"]


async def test_invalid_capture_id_does_not_break_application() -> None:
    async def application(scope, receive, send):  # type: ignore[no-untyped-def]
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": json.dumps({"ok": True}).encode()})

    recorder = Recorder()
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=CaptureMiddleware(application, recorder)), base_url="http://fixture"
    ) as client:
        response = await client.get("/", headers={"x-timeglass-action": "../../bad"})
    assert response.json() == {"ok": True}
    assert recorder.limitations == ["invalid or duplicate supplied action id"]
    assert recorder.actions[0].id != "../../bad"
