import copy

import pytest

from timeglass.demo import capture_demo
from timeglass.execution import ExecutionCancelled, ExecutionFailed, docker_command, execute
from timeglass.minimize import minimize
from timeglass.replay import replay


async def test_payload_reduction_removes_optional_data_and_keeps_identifiers() -> None:
    source = await capture_demo()
    result = await minimize(source)
    assert result.reason == "locally_reduced"
    assert result.reduced_bytes < result.original_bytes
    for action in result.capsule.actions:
        if action.request.method == "POST":
            assert "metadata" not in action.request.body
            assert action.request.body["event_id"] == "evt-1"
            assert action.request.body["order_id"] == "order-1"
    assert (await replay(result.capsule)).outcome == "same_failure"


async def test_reduction_resumes_reserved_attempts_and_cached_candidates() -> None:
    source = await capture_demo()
    saved = None
    calls = 0

    async def checkpoint(value):  # type: ignore[no-untyped-def]
        nonlocal saved
        saved = copy.deepcopy(value)

    async def interrupted(candidate):  # type: ignore[no-untyped-def]
        nonlocal calls
        calls += 1
        if calls == 7:
            raise RuntimeError("simulated interruption")
        return await replay(candidate)

    with pytest.raises(RuntimeError, match="interruption"):
        await minimize(source, runner=interrupted, on_checkpoint=checkpoint)
    assert saved is not None
    result = await minimize(source, checkpoint=saved)
    assert result.reason == "locally_reduced"
    assert result.reduced_actions == 3
    assert result.attempts <= 100
    assert len(result.checks) == result.attempts - 1  # one reserved execution was interrupted
    with pytest.raises(ValueError, match="different"):
        await minimize(source, budget=50, checkpoint=saved)


async def test_native_subprocess_replay_and_cancellation() -> None:
    source = await capture_demo()
    result = await execute(source)
    assert result.outcome == "same_failure"
    assert result.execution == "native subprocess"

    async def cancel() -> bool:
        return True

    with pytest.raises(ExecutionCancelled):
        await execute(source, control=cancel)
    with pytest.raises(ExecutionFailed, match="timeout"):
        await execute(source, deadline_seconds=0)


def test_docker_command_is_resource_bounded_and_has_no_host_mounts() -> None:
    command = docker_command("docker", "tg-run-test", "timeglass-runner:0.1.0")
    assert command[command.index("--network") + 1] == "none"
    assert "--read-only" in command
    assert "--memory" in command and "--pids-limit" in command
    assert "--cap-drop" in command
    assert "--volume" not in command and "-v" not in command and "--privileged" not in command
