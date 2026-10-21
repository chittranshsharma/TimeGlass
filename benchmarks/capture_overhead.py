"""Measure supported ASGI JSON capture overhead with an in-process HTTPX client."""

from __future__ import annotations

import argparse
import asyncio
import json
import platform
import statistics
import time
from pathlib import Path

import httpx
from fastapi import FastAPI

from timeglass.sdk import CaptureMiddleware, Recorder


def percentile(values: list[float], percentage: int) -> float:
    ordered = sorted(values)
    return ordered[max(0, (len(ordered) * percentage + 99) // 100 - 1)]


async def measure(client: httpx.AsyncClient, *, batch: int) -> tuple[list[float], float, float]:
    latencies: list[float] = []
    cpu_start = time.process_time()
    wall_start = time.perf_counter()
    for index in range(batch):
        started = time.perf_counter_ns()
        response = await client.post(
            "/ping", json={"message": "hello", "index": index},
            headers={"x-timeglass-action": f"action-{index}"},
        )
        assert response.status_code == 200 and response.json() == {"message": "hello", "index": index}
        latencies.append((time.perf_counter_ns() - started) / 1_000_000)
    wall = time.perf_counter() - wall_start
    cpu = time.process_time() - cpu_start
    return latencies, wall, cpu


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--batches", type=int, default=20)
    parser.add_argument("--batch-size", type=int, default=50)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if not 2 <= args.batches <= 100 or not 10 <= args.batch_size <= 100:
        parser.error("Use 2–100 batches and 10–100 requests per batch")

    app = FastAPI()

    @app.post("/ping")
    async def ping(body: dict[str, object]) -> dict[str, object]:
        return body

    samples: dict[str, list[float]] = {"plain": [], "captured": []}
    wall_totals = {"plain": 0.0, "captured": 0.0}
    cpu_totals = {"plain": 0.0, "captured": 0.0}
    for batch_index in range(args.batches):
        # Alternate order so cache and temperature drift affect both cases.
        order = ("plain", "captured") if batch_index % 2 == 0 else ("captured", "plain")
        for mode in order:
            recorder = Recorder() if mode == "captured" else None
            target = CaptureMiddleware(app, recorder) if recorder else app
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=target), base_url="http://fixture") as client:
                for warmup in range(5):
                    response = await client.post("/ping", json={"message": "hello", "index": warmup}, headers={"x-timeglass-action": f"warmup-{warmup}"})
                    assert response.status_code == 200
                if recorder:
                    recorder.actions.clear()
                    recorder.payload_bytes = 0
                latencies, wall, cpu = await measure(client, batch=args.batch_size)
            if recorder:
                assert len(recorder.actions) == args.batch_size and not recorder.limitations, recorder.limitations
            samples[mode].extend(latencies)
            wall_totals[mode] += wall
            cpu_totals[mode] += cpu

    result = {
        "method": "sequential in-process HTTPX ASGI POST of a small JSON body; five warmups per batch; alternating case order; no dependency capture, database, socket, disk or upload",
        "system": {"platform": platform.platform(), "python": platform.python_version()},
        "batches": args.batches,
        "requests_per_case": args.batches * args.batch_size,
        "plain": {"p50_ms": percentile(samples["plain"], 50), "p95_ms": percentile(samples["plain"], 95), "throughput_rps": args.batches * args.batch_size / wall_totals["plain"], "cpu_seconds": cpu_totals["plain"]},
        "captured": {"p50_ms": percentile(samples["captured"], 50), "p95_ms": percentile(samples["captured"], 95), "throughput_rps": args.batches * args.batch_size / wall_totals["captured"], "cpu_seconds": cpu_totals["captured"]},
        "median_latency_overhead_ms": statistics.median(samples["captured"]) - statistics.median(samples["plain"]),
    }
    payload = json.dumps(result, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(payload + "\n", encoding="utf-8")
    print(payload)


if __name__ == "__main__":
    asyncio.run(main())
