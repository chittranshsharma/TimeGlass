import json
import os
import re
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest

from timeglass.up import pick_socket
from timeglass.worker import worker_lock


def test_default_port_moves_on_but_an_explicit_port_does_not() -> None:
    first = pick_socket(None)
    taken = first.getsockname()[1]
    second = pick_socket(None)
    try:
        assert first.getsockname()[0] == "127.0.0.1"
        assert second.getsockname()[1] != taken
        with pytest.raises(ValueError, match=f"port {taken} is already in use"):
            pick_socket(taken)
    finally:
        first.close()
        second.close()


def test_a_port_used_on_every_address_counts_as_taken() -> None:
    with socket.socket() as other:
        other.bind(("0.0.0.0", 0))
        other.listen()
        with pytest.raises(ValueError, match="already in use"):
            pick_socket(other.getsockname()[1])


def test_sqlite_allows_one_worker(tmp_path: Path) -> None:
    url = f"sqlite:///{(tmp_path / 'tg.db').as_posix()}"
    with worker_lock(url):
        with pytest.raises(ValueError, match="already running"), worker_lock(url):
            pass
    with worker_lock(url):
        pass


def process_table() -> dict[int, int]:
    if sys.platform == "win32":
        script = "Get-CimInstance Win32_Process | Select-Object ProcessId,ParentProcessId | ConvertTo-Json -Compress"
        output = subprocess.run(["powershell", "-NoProfile", "-Command", script], capture_output=True, check=True).stdout
        return {row["ProcessId"]: row["ParentProcessId"] for row in json.loads(output)}
    output = subprocess.run(["ps", "-A", "-o", "pid=,ppid="], capture_output=True, check=True).stdout
    return {int(pid): int(parent) for pid, parent in (line.split() for line in output.splitlines())}


def descendants(root: int) -> set[int]:
    table, found = process_table(), {root}
    while added := {pid for pid, parent in table.items() if parent in found and pid not in found}:
        found |= added
    return found


def start(home: Path) -> tuple[subprocess.Popen[str], str]:
    options = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if sys.platform == "win32" else {}
    env = {**os.environ, "TIMEGLASS_HOME": str(home), "TIMEGLASS_DATABASE_URL": "", "TIMEGLASS_DATA_DIR": ""}
    process = subprocess.Popen(
        [sys.executable, "-m", "timeglass.cli", "up", "--no-browser", "--port", "0"],
        cwd=home, env=env, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, **options,  # type: ignore[call-overload]
    )
    assert process.stdout is not None
    lines = []
    for line in process.stdout:
        lines.append(line)
        if match := re.search(r"http://127\.0\.0\.1:\d+", line):
            return process, match.group()
    raise AssertionError("".join(lines))


def interrupt(process: subprocess.Popen[str]) -> None:
    process.send_signal(signal.CTRL_BREAK_EVENT if sys.platform == "win32" else signal.SIGINT)
    process.communicate(timeout=30)


def wait_for(client: httpx.Client, job_id: str, checks: int, runs: int) -> dict[str, object]:
    deadline = time.monotonic() + 40
    while time.monotonic() < deadline:
        job: dict[str, object] = client.get(f"/api/v1/jobs/{job_id}").json()
        progress = job["progress"]
        assert isinstance(progress, dict)
        if job["attempts"] == runs and progress.get("attempts", 0) >= checks:
            return job
        time.sleep(0.1)
    raise AssertionError("worker made no progress")


def test_up_serves_works_stops_cleanly_and_resumes(tmp_path: Path) -> None:
    process, address = start(tmp_path)
    try:
        with httpx.Client(base_url=address, timeout=15) as client:
            assert client.get("/ready").json() == {"database": True}
            capsule_id = client.post("/api/v1/demo/capture").json()["id"]
            job_id = client.post(f"/api/v1/capsules/{capsule_id}/minimizations", json={}).json()["job_id"]
            wait_for(client, job_id, 2, runs=1)
        second = subprocess.run(
            [sys.executable, "-m", "timeglass.cli", "up", "--no-browser"],
            env={**os.environ, "TIMEGLASS_HOME": str(tmp_path), "TIMEGLASS_DATABASE_URL": ""},
            capture_output=True, text=True, timeout=30,
        )
        assert second.returncode == 1 and "already running" in second.stderr
        family = descendants(process.pid)
        assert len(family) >= 2, "expected a running check"
        interrupt(process)
        time.sleep(0.5)
        assert not family & set(process_table())
    finally:
        process.kill()
    process, address = start(tmp_path)
    try:
        with httpx.Client(base_url=address, timeout=15) as client:
            started = time.monotonic()
            wait_for(client, job_id, 4, runs=1)  # A deliberate stop does not count as an attempt.
            assert time.monotonic() - started < 30, "an interrupted job must not wait out its lease"
        interrupt(process)
    finally:
        process.kill()
