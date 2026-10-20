import pytest

from timeglass.demo import capture_demo
from timeglass.minimize import minimize
from timeglass.policy import CapturePolicy
from timeglass.replay import replay
from timeglass.sdk import Recorder


def test_configurable_capture_redaction_and_bounds() -> None:
    policy = CapturePolicy(
        secret_fields=["ssn"], json_paths=["customer.email", "items.*.private"], max_body_bytes=1024
    )
    result = policy.redact(
        {
            "password": "pw",
            "ssn": "number",
            "customer": {"email": "mail", "name": "Alice"},
            "items": [{"private": "hidden", "label": "ok"}],
        }
    )
    assert result == {
        "password": "[REDACTED]",
        "ssn": "[REDACTED]",
        "customer": {"email": "[REDACTED]", "name": "Alice"},
        "items": [{"private": "[REDACTED]", "label": "ok"}],
    }
    recorder = Recorder(policy)
    assert recorder.body(b"x" * 1025) is None
    assert recorder.limitations == ["body exceeds capture limit"]


async def test_controlled_inputs_replay_and_missing_values_diverge() -> None:
    capsule = await capture_demo()
    assert [value.kind for value in capsule.controlled_values] == ["clock", "uuid", "clock", "uuid"]
    result = await replay(capsule)
    assert result.outcome == "same_failure"
    assert result.differences == []
    assert result.controlled_inputs == ["clock", "uuid"]
    capsule.controlled_values.pop(0)
    assert (await replay(capsule)).outcome == "inconclusive"


@pytest.mark.parametrize(("defect", "actions"), [("duplicate", 3), ("timeout", 2), ("inventory", 3)])
async def test_all_demo_failures_reduce_and_fixed_revision_passes(defect, actions) -> None:  # type: ignore[no-untyped-def]
    capsule = await capture_demo(defect)
    assert (await replay(capsule)).outcome == "same_failure"
    reduction = await minimize(capsule)
    assert reduction.reduced_actions == actions
    fixed = await replay(reduction.capsule, fixed=True)
    assert fixed.outcome == "passed", fixed


async def test_unknown_fixture_cannot_select_executable_code() -> None:
    capsule = await capture_demo()
    capsule.fixture = "untrusted-import"
    assert (await replay(capsule)).outcome == "invalid_scenario"
