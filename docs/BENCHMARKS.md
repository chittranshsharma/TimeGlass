# Local fixture measurements

20 October2026, Windows11 build26300, Python3.12.14, HTTPX0.28.1, FastAPI0.153.0, Pydantic2.14.1, SQLAlchemy2.1.5. Sequential in-process runs; fresh in-memory application state every attempt. No production traffic, Docker isolation or capture-overhead claim. No random input generator used.

| Synthetic defect | Same failure | Actions | Request bytes | Reduction attempts |100 replay runs |Reduction wall time |Fixed |
|---|---:|---:|---:|---:|---:|---:|---|
|Duplicate webhook|100/100|8→3|818→365|13|0.789s|0.114s|passed|
|Timeout retry|100/100|7→2|627→218|10|0.626s|0.143s|passed|
|Inventory oversell|100/100|8→3|718→353|15|0.671s|0.165s|passed|

Measured on the current development laptop; times are machine/load-specific, not deployment capacity estimates. Capsule timestamps and controlled UUID values vary, but fixture input semantics and revision are fixed. Every reduction ended `locally_reduced`, including repeated clean final checks. Request bytes count canonical action-request JSON, not complete network traffic or total artifact storage.

Reproduce with `uv run python benchmarks/run.py --defect duplicate --attempts 100 --output result.json`. Other defect choices: `timeout`, `inventory`. Set a dedicated disposable `TIMEGLASS_FIXTURE_DATABASE_URL` to measure real PostgreSQL state separately. Raw local results are `.timeglass/benchmark-{duplicate,timeout,inventory}-v2.json`. Server-worker subprocess overhead is not included in these measurements.

## ASGI capture microbenchmark

21 October 2026, Windows 11 build 26300, Intel Core Ultra 7 155U (14 logical processors), 15.4 GiB RAM, Python 3.12.14. Twenty alternating batches of 50 sequential requests per case (1,000 measured calls each), with five unmeasured warmups per batch. An in-process HTTPX ASGI client POSTed a small JSON object to the same FastAPI endpoint with the same action header. The captured case wrapped the app in CaptureMiddleware with a fresh Recorder per batch; every measured action was recorded without limitations. The test excludes sockets, HTTPX dependency recording, database, file I/O, and upload. Times include the client and response JSON check, so they are end-to-end for this microbenchmark only.

| Case | p50 request | p95 request | Sequential throughput | Process CPU for measured requests |
|---|---:|---:|---:|---:|
| Plain ASGI | 0.425 ms | 0.859 ms | 1,953 requests/s | 0.578 s |
| ASGI with capture | 0.551 ms | 1.153 ms | 1,466 requests/s | 0.672 s |

Measured median overhead: **0.127 ms per request** in this microbenchmark. These values are machine/load-specific; they are not production latency or throughput claims. Reproduce with `uv run python benchmarks/capture_overhead.py --output .timeglass/capture-overhead.json`. Raw local JSON is ignored by Git.
