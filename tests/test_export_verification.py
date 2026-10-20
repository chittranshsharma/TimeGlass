import pytest

from timeglass.demo import capture_demo
from timeglass.execution import ExecutionCancelled, ExecutionFailed
from timeglass.verification import verify_export


async def test_export_verification_cancels_child() -> None:
    async def cancelled() -> bool:
        return True

    with pytest.raises(ExecutionCancelled):
        await verify_export(await capture_demo(), cancelled)


async def test_export_verification_rejects_an_unrelated_failing_test() -> None:
    async def continue_checking() -> bool:
        return False

    capsule = await capture_demo()
    capsule.predicate.equals = "not-the-real-problem"
    with pytest.raises(ExecutionFailed, match="distinguish"):
        await verify_export(capsule, continue_checking)
