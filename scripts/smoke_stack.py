"""Exercise the running API and worker, including a verified exported test."""

from __future__ import annotations

import argparse
import io
import time
import zipfile

import httpx


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://127.0.0.1:8766")
    parser.add_argument("--execution", choices=("native", "docker"), default="native")
    options = parser.parse_args()

    with httpx.Client(base_url=options.url, timeout=15) as client:
        def request(method: str, path: str, **kwargs: object) -> httpx.Response:
            response = client.request(method, path, **kwargs)
            response.raise_for_status()
            return response

        def wait(job_id: str) -> dict[str, object]:
            deadline = time.monotonic() + 150
            while time.monotonic() < deadline:
                job: dict[str, object] = request("GET", f"/api/v1/jobs/{job_id}").json()
                if job["state"] == "succeeded":
                    return job
                if job["state"] in {"failed", "cancelled"}:
                    raise AssertionError(f"{job['kind']} ended {job['state']}: {job['error']}")
                time.sleep(0.5)
            raise AssertionError(f"Job {job_id} did not finish within 150 seconds")

        assert request("GET", "/ready").json()["database"] is True
        capsule_id = request("POST", "/api/v1/demo/capture?defect=duplicate").json()["id"]
        details = request("GET", f"/api/v1/capsules/{capsule_id}").json()
        assert details["complete"] and len(details["actions"]) >= 3
        listed = request("GET", "/api/v1/capsules", params={"complete": True, "project": details["project"]}).json()
        assert any(item["id"] == capsule_id for item in listed)

        def enqueue(path: str, body: dict[str, object]) -> dict[str, object]:
            job_id = request("POST", f"/api/v1/capsules/{capsule_id}/{path}", json=body).json()["job_id"]
            return wait(job_id)

        replay = enqueue("replays", {"execution": options.execution, "fixed": False})
        assert replay["result"]["outcome"] == "same_failure"
        shorter = enqueue("minimizations", {"execution": options.execution, "budget": 100, "fixed": False, "simplify_payloads": True})
        assert shorter["result"]["reduced_actions"] < shorter["result"]["original_actions"]
        compared = enqueue("comparisons", {"source_job": shorter["id"], "execution": options.execution})
        assert compared["result"]["broken"]["outcome"] == "same_failure"
        assert compared["result"]["fixed"]["outcome"] == "passed"
        checked = enqueue("export-checks", {"source_job": shorter["id"]})
        result = checked["result"]
        assert result["verified"] and result["revisions"]["faulty"]["outcome"] == "same_failure"
        assert result["revisions"]["fixed"]["outcome"] == "passed"
        bundle = request("GET", f"/api/v1/jobs/{checked['id']}/export").content
        with zipfile.ZipFile(io.BytesIO(bundle)) as archive:
            assert "test_regression.py" in archive.namelist()
        print(f"{options.url}: capture, {options.execution} replay, reduction, both-version check, and saved verified export passed")


if __name__ == "__main__":
    main()
