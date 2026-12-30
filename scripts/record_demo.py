"""Run every sample for real and save the results that the static demo page plays back."""

from __future__ import annotations

import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path

import httpx

import timeglass

TARGET = Path(__file__).resolve().parents[1] / "apps/web/public-demo"
WINDOWS = sys.platform == "win32"


def record(client: httpx.Client, defect: str, files: Path) -> dict[str, object]:
    def fetch(path: str) -> httpx.Response:
        return client.get(f"/api/v1{path}").raise_for_status()

    capsule_id = client.post(f"/api/v1/demo/capture?defect={defect}").raise_for_status().json()["id"]
    jobs: list[dict[str, object]] = []

    def run(path: str, **body: object) -> str:
        response = client.post(f"/api/v1/capsules/{capsule_id}/{path}", json=body).raise_for_status()
        job_id: str = response.json()["job_id"]
        deadline = time.monotonic() + 180
        while (job := fetch(f"/jobs/{job_id}").json())["state"] in {"queued", "running"}:
            assert time.monotonic() < deadline, f"{path} did not finish"
            time.sleep(0.25)
        assert job["state"] == "succeeded", job["error"]
        jobs.append(job)
        return job_id

    run("replays")
    run("replays", fixed=True)
    search = run("minimizations")
    run("comparisons", source_job=search)
    checked = run("export-checks", source_job=search)
    for path, name in (
        (f"/jobs/{checked}/export", f"{defect}-test.zip"),
        (f"/capsules/{capsule_id}/export", f"{defect}-all-steps.zip"),
        (f"/capsules/{capsule_id}/download", f"{defect}.json"),
    ):
        (files / name).write_bytes(fetch(path).content)
    print(f"{defect}: {', '.join(str(job['kind']) for job in jobs)}", flush=True)
    return {"defect": defect, "capsule": fetch(f"/capsules/{capsule_id}").json(), "jobs": jobs}


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="timeglass-demo-", ignore_cleanup_errors=True) as home:
        env = {key: value for key, value in os.environ.items() if not key.startswith("TIMEGLASS_")}
        process = subprocess.Popen(
            [sys.executable, "-m", "timeglass.cli", "up", "--no-browser", "--port", "0"],
            cwd=home, env={**env, "TIMEGLASS_HOME": home}, text=True, stdout=subprocess.PIPE,
            creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if WINDOWS else 0,
        )
        try:
            assert process.stdout is not None
            match = re.search(r"http://\S+", process.stdout.readline())
            assert match, "timeglass up did not start"
            staging = Path(home) / "demo"
            (staging / "files").mkdir(parents=True)
            with httpx.Client(base_url=match.group(), timeout=30) as client:
                samples = [record(client, defect, staging / "files") for defect in ("duplicate", "timeout", "inventory")]
            data = {"version": timeglass.__version__, "recorded_at": datetime.now(UTC).isoformat(), "samples": samples}
            (staging / "data.json").write_text(json.dumps(data, separators=(",", ":")), encoding="utf-8", newline="\n")
            # Replace the old recording only after a complete new one exists.
            shutil.rmtree(TARGET, ignore_errors=True)
            shutil.copytree(staging, TARGET)
            process.send_signal(signal.CTRL_BREAK_EVENT if WINDOWS else signal.SIGINT)
            process.wait(30)
        finally:
            process.kill()
    print(f"Saved to {TARGET}")


if __name__ == "__main__":
    main()
