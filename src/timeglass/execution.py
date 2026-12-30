"""Bounded child execution and optional Docker isolation for trusted fixtures."""

import argparse
import asyncio
import contextlib
import hashlib
import json
import os
import shutil
import socket
import sys
import time
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any, Literal

from timeglass import __version__
from timeglass.models import Capsule, ReplayResult, canonical, identifier

Control = Callable[[], Awaitable[bool]]
MAX_OUTPUT = 16 * 1024 * 1024
# Ctrl+C in the terminal must stop Timeglass, not make a running check look like a failed one.
# The parent kills its own checks when it stops. If the parent itself is killed, a check runs to its
# end and its result is discarded.
DETACHED: dict[str, Any] = (
    {"creationflags": 0x00000200} if sys.platform == "win32" else {"start_new_session": True}
)


class ExecutionCancelled(Exception):
    pass


class ExecutionFailed(Exception):
    pass


def docker_path() -> str | None:
    if configured := os.environ.get("TIMEGLASS_DOCKER"):
        return configured if Path(configured).is_file() else None
    if found := shutil.which("docker"):
        return found
    candidate = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs/DockerDesktop/resources/bin/docker.exe"
    return str(candidate) if candidate.is_file() else None


def runner_image() -> str:
    # The tag follows the replay contract; an older image would drop newer result fields.
    return os.environ.get("TIMEGLASS_RUNNER_IMAGE") or f"timeglass-runner:{__version__}"


async def _docker_succeeds(*args: str) -> bool:
    executable = docker_path()
    if not executable:
        return False
    process = await asyncio.create_subprocess_exec(
        executable, *args, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL
    )
    try:
        return await asyncio.wait_for(process.wait(), timeout=4) == 0
    except TimeoutError:
        process.kill()
        await process.wait()
        return False


async def docker_ready() -> bool:
    return await _docker_succeeds("info", "--format", "{{.ServerVersion}}")


async def runner_ready() -> bool:
    """The engine responds and already holds the matching image. Timeglass never pulls one."""
    return await _docker_succeeds("image", "inspect", runner_image())


def workspace_scope() -> str:
    return hashlib.sha256(f"{socket.gethostname()}:{Path.cwd().resolve()}".encode()).hexdigest()[:24]


def docker_command(executable: str, name: str, image: str, *, owner: tuple[str, str] | None = None) -> list[str]:
    labels = ["--label", f"timeglass.workspace={workspace_scope()}"]
    if owner:
        labels.extend(["--label", f"timeglass.job={owner[0]}", "--label", f"timeglass.lease={owner[1]}"])
    return [
        executable,
        "run",
        "--rm",
        "--pull",
        "never",
        "-i",
        "--name",
        name,
        "--label",
        f"timeglass.run={name}",
        "--network",
        "none",
        "--read-only",
        "--cap-drop",
        "ALL",
        "--security-opt",
        "no-new-privileges",
        "--memory",
        "384m",
        "--cpus",
        "1",
        "--pids-limit",
        "64",
        "--tmpfs",
        "/tmp:rw,noexec,nosuid,size=16777216",
        *labels,
        image,
        "python",
        "-m",
        "timeglass.execution",
        "--child",
    ]


async def cleanup_owned_container(executable: str, name: str) -> bool:
    process = await asyncio.create_subprocess_exec(
        executable,
        "inspect",
        "--format",
        '{{ index .Config.Labels "timeglass.run" }}',
        name,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
    )
    try:
        output, _ = await asyncio.wait_for(process.communicate(), 5)
        if process.returncode == 0 and output.decode().strip() == name:
            removal = await asyncio.create_subprocess_exec(
                executable,
                "rm",
                "-f",
                name,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
            )
            try:
                await asyncio.wait_for(removal.wait(), 5)
                return removal.returncode == 0
            except TimeoutError:
                removal.kill()
                await removal.wait()
    except (OSError, TimeoutError):
        if process.returncode is None:
            process.kill()
            await process.wait()
    return False


async def reclaim_job_containers(job_id: str, current_token: str) -> int:
    """Only reclaim an expired job's runs in this checkout and on this host."""
    executable = docker_path()
    if not executable:
        raise ExecutionFailed("Docker CLI is not available")

    async def output(*args: str) -> bytes:
        proc = await asyncio.create_subprocess_exec(executable, *args, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
        try:
            result, _ = await asyncio.wait_for(proc.communicate(), 5)
            if proc.returncode:
                raise ExecutionFailed("Docker resource inspection failed")
            if len(result) > 65536:
                raise ExecutionFailed("Docker resource inspection exceeds limit")
            return result
        except BaseException:
            if proc.returncode is None:
                proc.kill()
                await proc.wait()
            raise

    scope = workspace_scope()
    names = (await output("ps", "-a", "--format", "{{.Names}}", "--filter", f"label=timeglass.job={job_id}", "--filter", f"label=timeglass.workspace={scope}")).decode().splitlines()
    removed = 0
    for name in names:
        labels = json.loads(await output("inspect", "--format", "{{json .Config.Labels}}", name))
        if labels.get("timeglass.workspace") == scope and labels.get("timeglass.job") == job_id and labels.get("timeglass.lease") != current_token:
            removed += await cleanup_owned_container(executable, name)
    return removed


async def execute(
    capsule: Capsule,
    *,
    fixed: bool = False,
    mode: Literal["native", "docker"] = "native",
    control: Control | None = None,
    deadline_seconds: float = 45,
    fixture_database_url: str | None = None,
    owner: tuple[str, str] | None = None,
) -> ReplayResult:
    name = "tg-run-" + identifier()
    executable = docker_path() if mode == "docker" else None
    if mode == "docker" and not executable:
        raise ExecutionFailed("Docker CLI is not available")
    if mode == "docker" and fixture_database_url:
        raise ExecutionFailed("network-disabled Docker runner cannot use a host database URL")
    if mode == "docker" and capsule.fixture not in {"checkout-v1", "timeout-v1", "inventory-v1"}:
        raise ExecutionFailed(
            "custom projects require a verified project-specific Docker image; native trusted adapters are available"
        )
    command = (
        docker_command(executable, name, runner_image(), owner=owner)
        if executable
        else [sys.executable, "-m", "timeglass.execution", "--child"]
    )
    # Native children inherit runtime essentials, never API/provider credentials.
    env = {
        key: value
        for key, value in os.environ.items()
        if key.upper()
        in {"PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "COMSPEC", "VIRTUAL_ENV", "PYTHONPATH"}
    }
    if fixture_database_url and mode == "native":
        env["TIMEGLASS_FIXTURE_DATABASE_URL"] = fixture_database_url
    if mode == "native":
        from timeglass.projects import registry_path

        if registry_path().is_file():
            env["TIMEGLASS_TRUSTED_PROJECTS"] = str(registry_path())
    process = await asyncio.create_subprocess_exec(
        *command,
        env=None if executable else env,
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        **DETACHED,
    )

    async def bounded_read(stream: asyncio.StreamReader | None, limit: int) -> bytes:
        assert stream is not None
        output = bytearray()
        while chunk := await stream.read(65536):
            output.extend(chunk)
            if len(output) > limit:
                raise ExecutionFailed("runner output exceeds limit")
        return bytes(output)

    async def communicate() -> bytes:
        assert process.stdin is not None
        stdout = asyncio.create_task(bounded_read(process.stdout, MAX_OUTPUT))
        stderr = asyncio.create_task(bounded_read(process.stderr, 65536))
        try:
            process.stdin.write(canonical({"capsule": capsule.model_dump(), "fixed": fixed}).encode())
            await process.stdin.drain()
            process.stdin.close()
            output, _ = await asyncio.gather(stdout, stderr)
            await process.wait()
            return output
        finally:
            for task in (stdout, stderr):
                if not task.done():
                    task.cancel()
            await asyncio.gather(stdout, stderr, return_exceptions=True)

    task = asyncio.create_task(communicate())
    started = time.monotonic()
    try:
        while not task.done():
            if time.monotonic() - started > deadline_seconds:
                raise ExecutionFailed("runner exceeded execution timeout")
            if control and await control():
                raise ExecutionCancelled()
            await asyncio.wait({task}, timeout=0.25)
        output = await task
        if process.returncode:
            raise ExecutionFailed(
                f"runner failed with exit code {process.returncode}; no live network fallback"
            )
        result = ReplayResult.model_validate_json(output)
        result.execution = "docker (network disabled)" if mode == "docker" else "native subprocess"
        return result
    finally:
        if process.returncode is None:
            process.kill()
            await process.wait()
        if not task.done():
            task.cancel()
        with contextlib.suppress(asyncio.CancelledError, Exception):
            await task
        if executable:
            await cleanup_owned_container(executable, name)


def child_main() -> None:
    import json

    from timeglass.replay import replay

    payload = sys.stdin.buffer.read(8 * 1024 * 1024 + 1)
    if len(payload) > 8 * 1024 * 1024:
        raise ValueError("runner input exceeds limit")
    data = json.loads(payload)
    capsule = Capsule.model_validate(data["capsule"])
    result = asyncio.run(
        replay(
            capsule,
            fixed=bool(data.get("fixed", False)),
            fixture_database_url=os.environ.get("TIMEGLASS_FIXTURE_DATABASE_URL"),
        )
    )
    sys.stdout.write(result.model_dump_json())


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--child", action="store_true", required=True)
    parser.parse_args()
    child_main()
