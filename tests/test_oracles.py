from contextlib import contextmanager
from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI

import timeglass.replay as replay_module
from timeglass.demo import capture_demo
from timeglass.minimize import minimize
from timeglass.models import Capsule, Predicate
from timeglass.projects import TrustedProject
from timeglass.replay import json_value, replay
from timeglass.sdk import CaptureMiddleware, Recorder


@pytest.mark.parametrize("path,expected", [("result.items.0.count", (True, 3)), ("/result/items/0/count", (True, 3)), ("/a~1b/~0key", (True, None)), ("result.items.9", (False, None)), ("missing", (False, None))])
def test_nested_assertions_distinguish_missing_from_null(path: str, expected: tuple) -> None:
    assert json_value({"result": {"items": [{"count": 3}]}, "a/b": {"~key": None}}, path) == expected


async def test_named_fixture_assertion_reduces_and_checks_fixed() -> None:
    capsule = await capture_demo()
    capsule.predicate = Predicate(kind="fixture", action_id="audit", status=200, field="duplicate_order_count", equals=1, healthy_equals=0)
    assert (await replay(capsule)).outcome == "same_failure"
    reduced = await minimize(capsule)
    assert reduced.reduced_actions == 3
    assert (await replay(reduced.capsule, fixed=True)).outcome == "passed"
    capsule.predicate.field = "unregistered"
    assert (await replay(capsule)).outcome == "invalid_scenario"


async def test_exception_capture_replay_and_fix_preserve_signature(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def make_app(fixed: bool = False) -> FastAPI:
        app = FastAPI()

        @app.get("/crash")
        async def crash() -> dict:
            if not fixed:
                raise RuntimeError("secret exception text must never be stored")
            return {"result": {"state": "ok"}}

        return app

    recorder = Recorder()
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=CaptureMiddleware(make_app(), recorder)), base_url="http://fixture") as client:
        with pytest.raises(RuntimeError):
            await client.get("/crash", headers={"x-timeglass-action": "crash"})
    assert not recorder.limitations
    evidence = recorder.actions[0].exception
    assert evidence is not None
    assert "secret exception" not in recorder.actions[0].model_dump_json()
    assert not any(str(tmp_path) in frame for frame in evidence.frames)
    source = Capsule(project="exception-test", fixture="custom-exception", revision="faulty", actions=recorder.actions, predicate=Predicate(kind="exception", action_id="crash", status=200, field="/result/state", equals=evidence.model_dump(), healthy_equals="ok"))

    @contextmanager
    def factory(project, transport, *, fixed, controlled):  # type: ignore[no-untyped-def]
        yield make_app(fixed)

    monkeypatch.setattr(replay_module, "registered", lambda _: TrustedProject(factory="example:fixture", source_dir=str(tmp_path)))
    monkeypatch.setattr(replay_module, "trusted_application", factory)
    assert (await replay(source)).outcome == "same_failure"
    assert (await replay(source, fixed=True)).outcome == "passed"
    reduced = await minimize(source)
    assert reduced.reason == "locally_reduced"
    source.predicate.equals["frames"] = ["different:frame"]
    assert (await replay(source)).outcome == "different_failure"


async def test_nested_response_predicate_runs_against_actual_fixture() -> None:
    capsule = await capture_demo()
    capsule.predicate = Predicate(action_id="audit", status=200, field="/orders/0", equals="order-1", healthy_equals=None)
    assert (await replay(capsule)).outcome == "same_failure"
    # The fixed response has an empty list, not the configured healthy value. Missing is not success.
    assert (await replay(capsule, fixed=True)).outcome == "different_failure"
