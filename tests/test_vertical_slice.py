import json

import httpx
import pytest
from hypothesis import given
from hypothesis import strategies as st
from pydantic import ValidationError

from timeglass.demo import capture_demo
from timeglass.minimize import candidate, minimize
from timeglass.models import Capsule, Dependency, Request, Response, canonical
from timeglass.replay import PlaybackTransport, replay
from timeglass.sdk import CaptureMiddleware, Recorder, redact, scope_id


async def test_capture_replay_minimize_and_fixed_revision() -> None:
    capsule = await capture_demo()
    assert capsule.complete
    assert len(capsule.actions) == 8
    assert len(capsule.dependencies) == 2
    for _ in range(5):
        result = await replay(capsule)
        assert result.outcome == "same_failure", result
        assert result.consumed == 2
    reduction = await minimize(capsule)
    assert reduction.reason == "locally_reduced"
    assert reduction.reduced_actions == 3
    assert [a.id for a in reduction.capsule.actions] == ["first", "duplicate", "audit"]
    assert (await replay(reduction.capsule, fixed=True)).outcome == "passed"
    assert reduction.attempts <= 100


async def test_incomplete_and_missing_recordings_do_not_succeed() -> None:
    capsule = await capture_demo()
    assert (await replay(capsule.model_copy(update={"complete": False}))).outcome == "inconclusive"
    missing = capsule.model_copy(update={"dependencies": []})
    result = await replay(missing)
    assert result.outcome == "inconclusive"
    assert "unrecorded dependency" in result.diagnostics[0]
    reduction = await minimize(missing)
    assert reduction.reason == "unstable_baseline"


async def test_mismatched_and_unused_recordings_are_explicit() -> None:
    capsule = await capture_demo()
    bad = capsule.model_copy(deep=True)
    bad.dependencies[0].body = {"event_id": "wrong"}
    assert (await replay(bad)).outcome == "inconclusive"
    extra = Dependency(
        scope="audit", method="GET", url="https://extra.invalid", response=Response(status=200)
    )
    bad = capsule.model_copy(update={"dependencies": [*capsule.dependencies, extra]})
    result = await replay(bad)
    assert result.outcome == "inconclusive"
    assert "unused" in result.diagnostics[0]


async def test_prerequisites_are_preserved() -> None:
    capsule = await capture_demo()
    capsule.actions[-1].requires = ["noise-0"]
    assert candidate(capsule, {"first", "duplicate", "audit"}) is None
    result = await minimize(capsule)
    assert "noise-0" in [action.id for action in result.capsule.actions]
    assert (await replay(result.capsule)).outcome == "same_failure"


async def test_budget_is_enforced_and_final_validation_runs() -> None:
    result = await minimize(await capture_demo(), budget=6)
    assert result.attempts == 6
    assert result.reason == "budget_exhausted"
    assert result.checks[-3:] == ["same_failure"] * 3


async def test_schema_rejects_invalid_graph_and_external_application_url() -> None:
    capsule = (await capture_demo()).model_dump()
    capsule["actions"][0]["requires"] = ["audit"]
    with pytest.raises(ValidationError):
        Capsule.model_validate(capsule)
    with pytest.raises(ValidationError):
        Request(method="GET", path="https://production.example/charge")


async def test_capture_preserves_response_and_redacts_request_secrets() -> None:
    async def echo(scope, receive, send):  # type: ignore[no-untyped-def]
        message = await receive()
        await send(
            {
                "type": "http.response.start",
                "status": 200,
                "headers": [(b"content-type", b"application/json")],
            }
        )
        await send({"type": "http.response.body", "body": message["body"]})

    recorder = Recorder()
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=CaptureMiddleware(echo, recorder)), base_url="http://fixture"
    ) as client:
        response = await client.post(
            "/echo?token=private",
            json={"password": "secret-value", "nested": {"token": "abc"}},
            headers={"authorization": "Bearer sensitive"},
        )
    assert response.json()["password"] == "secret-value"
    stored = json.dumps(recorder.actions[0].model_dump())
    assert "secret-value" not in stored
    assert "sensitive" not in stored
    assert "private" not in stored
    assert "abc" not in stored


async def test_recorded_timeout_does_not_call_network() -> None:
    capsule = await capture_demo()
    capsule.dependencies[0] = capsule.dependencies[0].model_copy(
        update={"response": None, "error": "timeout"}
    )
    transport = PlaybackTransport(capsule)
    token = scope_id.set("first")
    try:
        async with httpx.AsyncClient(transport=transport) as client:
            with pytest.raises(httpx.ReadTimeout):
                await client.post("https://payment.invalid/verify", json={"event_id": "evt-1"})
    finally:
        scope_id.reset(token)


async def test_unrelated_assertion_response_is_not_a_successful_fix() -> None:
    capsule = await capture_demo()
    capsule.predicate.status = 500
    assert (await replay(capsule)).outcome == "different_failure"
    capsule.predicate.status = 200
    capsule.predicate.equals = "unrelated_failure"
    assert (await replay(capsule)).outcome == "different_failure"


async def test_identical_calls_use_occurrence_order_within_scope() -> None:
    capsule = await capture_demo()
    first = capsule.dependencies[0]
    second = first.model_copy(
        update={"id": "second-occurrence", "response": Response(status=200, body={"occurrence": 2})}
    )
    transport = PlaybackTransport(capsule.model_copy(update={"dependencies": [first, second]}))
    token = scope_id.set("first")
    try:
        async with httpx.AsyncClient(transport=transport) as client:
            a = await client.post(first.url, json=first.body)
            b = await client.post(first.url, json=first.body)
    finally:
        scope_id.reset(token)
    assert a.json() == {"verified": True}
    assert b.json() == {"occurrence": 2}
    assert len(transport.consumed) == 2


@given(st.dictionaries(st.text(alphabet="abc", min_size=1, max_size=5), st.integers()))
def test_canonical_json_is_order_independent(value: dict[str, int]) -> None:
    assert canonical(value) == canonical(dict(reversed(list(value.items()))))


@given(st.text())
def test_redaction_never_preserves_secret_values(value: str) -> None:
    assert redact({"password": value}) == {"password": "[REDACTED]"}
