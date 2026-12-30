"""Explicit live Docker gate; never invoked by normal native tests."""

import asyncio

from timeglass.demo import capture_demo
from timeglass.execution import (
    ExecutionCancelled,
    cleanup_owned_container,
    docker_command,
    docker_path,
    execute,
    reclaim_job_containers,
    workspace_scope,
)
from timeglass.models import identifier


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
    job_id = identifier()
    names = []
    try:
        for lease, scope in (("expired", workspace_scope()), ("current", workspace_scope()), ("expired", "other-workspace")):
            name = "tg-run-" + identifier()
            names.append(name)
            command = docker_command(executable, name, "timeglass-runner:0.2.0", owner=(job_id, lease))
            command[command.index("-i")] = "-d"
            command[command.index(f"timeglass.workspace={workspace_scope()}")] = f"timeglass.workspace={scope}"
            command[-4:] = ["python", "-c", "import time; time.sleep(30)"]
            process = await asyncio.create_subprocess_exec(*command, stdout=asyncio.subprocess.DEVNULL)
            assert await process.wait() == 0
        assert await reclaim_job_containers(job_id, "current") == 1
        # The active lease and the other workspace's container must both survive.
        for name in names[1:]:
            process = await asyncio.create_subprocess_exec(executable, "inspect", "--format", "{{.State.Running}}", name, stdout=asyncio.subprocess.PIPE)
            output, _ = await process.communicate()
            assert process.returncode == 0 and output.strip() == b"true"
    finally:
        for name in names:
            await cleanup_owned_container(executable, name)
    process = await asyncio.create_subprocess_exec(
        executable, "ps", "-aq", "--filter", "label=timeglass.run",
        stdout=asyncio.subprocess.PIPE,
    )
    output, _ = await process.communicate()
    assert process.returncode == 0 and not output.strip(), "owned runner containers remain; inspect, do not prune unrelated resources"
    print("Three Docker faulty/fixed fixtures, cancellation and expired-lease container recovery passed; active leases and other workspaces preserved; no runner remains.")


if __name__ == "__main__":
    asyncio.run(main())
