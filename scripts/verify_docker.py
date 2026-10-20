"""Explicit live Docker gate; never invoked by normal native tests."""

import asyncio

from timeglass.demo import capture_demo
from timeglass.execution import ExecutionCancelled, docker_path, execute


async def main() -> None:
    for defect in ("duplicate", "timeout", "inventory"):
        capsule = await capture_demo(defect)
        assert (await execute(capsule, mode="docker")).outcome == "same_failure"
        assert (await execute(capsule, mode="docker", fixed=True)).outcome == "passed"
    async def cancel() -> bool:
        return True

    try:
        await execute(await capture_demo(), mode="docker", control=cancel)
    except ExecutionCancelled:
        pass
    else:
        raise AssertionError("cancellation was ignored")
    executable = docker_path()
    assert executable
    process = await asyncio.create_subprocess_exec(
        executable, "ps", "-aq", "--filter", "label=timeglass.run",
        stdout=asyncio.subprocess.PIPE,
    )
    output, _ = await process.communicate()
    assert process.returncode == 0 and not output.strip(), "owned runner containers remain; inspect, do not prune unrelated resources"
    print("Three Docker faulty/fixed fixtures and cancellation passed; no Timeglass runner remains.")


if __name__ == "__main__":
    asyncio.run(main())
