"""Measure the supported local fixture; results are not production performance claims."""

import argparse
import asyncio
import json
import os
import platform
import time
from importlib.metadata import version
from pathlib import Path

from timeglass.demo import capture_demo
from timeglass.minimize import minimize
from timeglass.models import Capsule, ReplayResult
from timeglass.replay import replay


async def measure(attempts: int, defect: str = "duplicate") -> dict:
    capsule = await capture_demo(defect)
    fixture_url = os.environ.get("TIMEGLASS_FIXTURE_DATABASE_URL")

    async def runner(candidate: Capsule) -> ReplayResult:
        return await replay(candidate, fixture_database_url=fixture_url)

    outcomes = []
    start = time.perf_counter()
    for _ in range(attempts):
        outcomes.append((await runner(capsule)).outcome)
    replay_seconds = time.perf_counter() - start
    start = time.perf_counter()
    reduction = await minimize(capsule, runner=runner)
    return {
        "fixture": capsule.fixture,
        "capture_revision": capsule.revision,
        "state": "isolated PostgreSQL schema" if fixture_url else "fresh in-memory fixture",
        "execution": "in-process; no container isolation",
        "python": platform.python_version(),
        "platform": platform.platform(),
        "versions": {name: version(name) for name in ["httpx", "fastapi", "pydantic", "sqlalchemy"]},
        "attempts": attempts,
        "same_failure": outcomes.count("same_failure"),
        "other_outcomes": sorted(set(outcomes) - {"same_failure"}),
        "replay_seconds": replay_seconds,
        "original_actions": len(capsule.actions),
        "reduced_actions": reduction.reduced_actions,
        "original_bytes": reduction.original_bytes,
        "reduced_bytes": reduction.reduced_bytes,
        "minimization_attempts": reduction.attempts,
        "minimization_seconds": time.perf_counter() - start,
        "stopping_reason": reduction.reason,
        "fixed_outcome": (
            await replay(reduction.capsule, fixed=True, fixture_database_url=fixture_url)
        ).outcome,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--attempts", type=int, default=100)
    parser.add_argument("--defect", choices=["duplicate", "timeout", "inventory"], default="duplicate")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if not 1 <= args.attempts <= 1000:
        parser.error("attempts must be between 1 and 1000")
    result = asyncio.run(measure(args.attempts, args.defect))
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(result, stream, indent=2)
    print(json.dumps(result, indent=2))
