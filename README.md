# Timeglass

**Turn a backend bug into a small, repeatable test.** Record supported API activity, replay the failure against clean state, remove unnecessary steps, check a corrected revision, and download a standalone pytest regression test. The dashboard explains each step in plain language, with technical evidence one click away.

Local-first and free to run. PostgreSQL and the core investigation flow need no AI account; Groq and Ollama are optional. This release supports three built-in FastAPI fixtures and explicitly registered trusted local adapters—it is **not** a universal production recorder. [See exact compatibility](docs/COMPATIBILITY.md).

![Timeglass dashboard showing the duplicate-order investigation and evidence timeline](docs/images/dashboard.png)

### What the working release does

| Capture | Investigate | Turn it into a test |
|---|---|---|
| ASGI requests and supported HTTPX dependency replies, with bounded redaction | Reproduce a specific failure, inspect the timeline, shorten actions and payloads, compare a corrected revision | Run an exported pytest bundle against faulty and fixed revisions before offering the checked ZIP |

The PostgreSQL-backed worker persists progress across refreshes. The native host worker can run network-disabled Docker replay; Compose uses isolated child processes inside its worker container. The UI supports search, filters, deep links, keyboard navigation, cancellation, and optional evidence-cited AI explanations. See [architecture](docs/ARCHITECTURE.md) and the [observed phase gates](docs/PROGRESS.md).

![The reduction view showing eight recorded actions shortened to three](docs/images/reduction.png)

<details><summary>See the mobile dashboard</summary><p><img src="docs/images/mobile.png" width="300" alt="Timeglass guided investigation at a 390-pixel mobile width"></p></details>

### Measured on the synthetic fixtures

These are **observed local, sequential in-process results**, not production benchmarks, user productivity estimates, or guarantees for arbitrary applications. Each failure was checked 100 times in a freshly reset fixture; reduction also ran repeated baseline and final checks.

| Synthetic defect | Same failure | Actions kept | Request JSON bytes | Reduction checks | Corrected revision |
|---|---:|---:|---:|---:|---|
| Duplicate order | 100/100 | 8 → 3 | 818 → 365 | 13 | Passed |
| Timeout retry | 100/100 | 7 → 2 | 627 → 218 | 10 | Passed |
| Inventory oversell | 100/100 | 8 → 3 | 718 → 353 | 15 | Passed |

An additional in-process ASGI microbenchmark on the development laptop measured median request latency of **0.425 ms** without capture and **0.551 ms** with capture (**+0.127 ms**). It excludes sockets, dependencies, database and upload; it is not a real-network overhead claim. [Methods, environment and limitations](docs/BENCHMARKS.md). The [prerecorded walkthrough](docs/walkthrough.html) is a self-contained offline HTML file; download or clone the repository and open it locally to interact with it.

## Open this installation

For a fresh local Docker setup, install Docker Desktop and run from the repository root:

```powershell
docker compose up --build -d
docker compose ps
```

Open **http://127.0.0.1:8765** and click **Try this example**. This starts PostgreSQL, migrations, the API, and the verification worker; no Groq key or Ollama model is required. The Compose worker runs bounded child processes inside its container, not host-Docker replay. The default port must be free; set `$env:TIMEGLASS_PORT='8766'` before starting if another service uses 8765. `docker compose down` stops the stack without deleting its named data volumes. A completely fresh second-machine installation remains unverified; report any platform-specific issue.

To reopen the native Windows development installation used for the measurements, run from this repository in PowerShell:

```powershell
powershell -NoProfile -File scripts/start-local.ps1
```

Open **http://127.0.0.1:8765**. The script starts the existing portable development PostgreSQL if present, applies migrations, and starts this checkout's API and worker. `-Build` rebuilds the dashboard. Logs: `.timeglass/logs`. Stop API/worker without deleting data using `scripts/stop-local.ps1`.

The local development database uses loopback-only trust authentication. Do not expose it or reuse it for production.

## Fresh native setup

Requirements: Python 3.12+, uv, Node 24+, pnpm 11, and local PostgreSQL. Initial dependency installation needs internet; core workflows then need no cloud service.

```powershell
uv sync --frozen
pnpm install --frozen-lockfile
pnpm build
# Only when .env does not already exist:
Copy-Item .env.example .env
# Edit TIMEGLASS_DATABASE_URL for your local PostgreSQL database.
uv run alembic upgrade head
uv run python -m timeglass.cli serve
# Second terminal, same directory:
uv run python -m timeglass.cli worker
```

API and worker share `.env` and `.timeglass/artifacts`. Never commit `.env`. Browser code does not receive provider keys. `/docs` is the generated API reference; `/ready` checks the migrated metadata database. The API rejects non-local Host/Origin values and requests over 8 MiB. No shared-network authentication is provided.

## Browser walkthrough

1. Choose **Order created twice**, **Order repeated after a delay**, or **Not enough stock**, then click **Try this example**. These are synthetic defects, not production incidents.
2. Read the steps and evidence in **What happened**. Switch on **Developer view** for routes, status codes, raw JSON, and the check location.
3. Follow the four guided actions: **Run it again**, **Find the shortest example**, **Check the fix**, and **Prepare a test**. The last action runs the exported test against both faulty and fixed revisions before **Download the checked test** appears.
4. Use **Filter recordings** to narrow the list by app, version, completeness, date, or observed check result. Open **Shorter example** for retained/removed actions and stopping reason.
5. Optionally choose Groq or Ollama in **AI explanation**, select a discovered model, and click **Explain what happened**.

Job state survives refresh. The timeline is virtualized, supports arrow keys, and selected events are deep-linked. SSE progress reconnects with polling fallback. Cancellation, incomplete capture and model failures are explicit.

## CLI without database or model

```powershell
uv run timeglass demo --output capsule.json
uv run timeglass replay capsule.json
uv run timeglass minimize capsule.json --output reduced.json
uv run timeglass replay reduced.json --fixed
uv run timeglass export reduced.json --output regression.zip
```

Output files are created exclusively; choose new paths when repeating commands. These CLI commands execute trusted fixtures in-process; dashboard worker jobs use bounded child processes.

Extract the ZIP into a separate directory, create a fresh Python environment, install `requirements.txt`, and run `python -m pytest -q`. The regression test **fails intentionally** for the faulty revision. Set `$env:TIMEGLASS_REVISION='fixed'` and rerun: it should pass. No Timeglass server is needed.

## Capture your own trusted application

Use `Recorder`, `CaptureMiddleware`, and `RecordingTransport` from `timeglass.sdk`; ASGI middleware observes requests and the transport tees supported HTTPX interactions. Use explicit sequential action scopes and prerequisites. `CapturePolicy` controls allowed headers, secret fields/JSON paths and limits. Time/UUID hooks are opt-in; see `timeglass.controls`. The dashboard's **Capture setup** contains an SDK example.

Replay requires a trusted local context-manager factory with signature `factory(transport=..., fixed=..., controlled=...)`, yielding an ASGI app and resetting/tearing down its fixture state. Register executable configuration locally, never in a shared capsule:

```powershell
uv run timeglass trust-project my-fixture --factory my_adapter:fixture --source C:\path\to\project --export-file my_adapter.py
```

See `tests/test_projects_storage.py` for a custom adapter and portable export example. Only allowlisted source files enter custom exports; install the application's additional dependencies separately. Native execution is trusted code, **not a hostile-code sandbox**. Custom Docker adapters are deliberately rejected until image integration is verified.

For built-in database-backed fixtures, explicitly set `TIMEGLASS_FIXTURE_DATABASE_URL` to a disposable database ending `_test` or `_fixture`. Each attempt creates/removes its own schema. This does not capture production database state.

## Optional AI

Save `GROQ_API_KEY` in ignored `.env`. Choose Groq and a discovered structured-output-compatible model in the dashboard. Only clicking Explain sends bounded, redacted evidence. Successful reports are cached in PostgreSQL by evidence/provider/model/prompt version. Rate limits receive bounded cancellable retries; long provider delays fail cleanly without retrying early. No automatic provider switch or paid upgrade. Your provider account's limits still apply.

For Ollama, [install Ollama](https://docs.ollama.com/quickstart), download a local model, and start its loopback server. Select **Ollama** and a discovered model in the dashboard. No model is installed automatically. `OLLAMA_BASE_URL` defaults to `http://127.0.0.1:11434`; only loopback HTTP endpoints are accepted. Use native mode for host Ollama: container loopback does not address the host. Timeglass uses Ollama's native [`/api/tags`](https://docs.ollama.com/api/tags) and [`/api/chat` structured output](https://docs.ollama.com/capabilities/structured-outputs), not a cloud fallback.

Both providers validate against the same report schema. Facts must cite existing action IDs; invalid output is rejected. AI cannot execute fixes or decide replay outcomes. Ollama request/response contracts are tested, but **live local-model output has not been verified** because no model is installed on this machine. Compatibility can vary by local model/runtime.

## Docker

```powershell
powershell -NoProfile -File scripts/verify-docker.ps1
# Run the core stack alongside the native app on port 8766:
$env:TIMEGLASS_PORT='8766'
docker compose up --build -d
uv run python scripts/smoke_stack.py --url http://127.0.0.1:8766
# Optional live crash/recovery check; clears only disposable timeglass_test metadata.
$env:TIMEGLASS_TEST_DATABASE_URL='postgresql+psycopg://timeglass@127.0.0.1:55432/timeglass_test'
uv run python scripts/verify_worker_crash.py
```

The verification script passed on this host with Docker Engine 29.9.1. It checks three faulty/fixed scenarios, cancellation, and lease-scoped cleanup. The separate Compose smoke script checks capture, replay, minimization, fixed revision, and the saved verified export. The optional crash script terminates only the worker it starts; it requires a migrated disposable database whose name ends in _test. For the default port, stop native API/worker first and omit TIMEGLASS_PORT. These scripts do not modify Windows features or reboot.

Docker replay uses no network, read-only filesystem, non-root image, CPU/memory/PID limits, dropped capabilities and no host mounts/socket. API receives no Docker socket. Compose's worker executes child processes inside its worker container; per-replay Docker requires the native host worker with engine access. These modes have different isolation. Never use broad Docker prune commands for cleanup.

## Verify and benchmark

```powershell
uv run ruff check src tests migrations scripts
uv run mypy src
pnpm typecheck
pnpm build
# Dedicated migrated test database only: integration tests clear its metadata.
$env:TIMEGLASS_TEST_DATABASE_URL='postgresql+psycopg://timeglass@127.0.0.1:55432/timeglass_test'
uv run pytest -q
uv run python benchmarks/run.py --defect duplicate --attempts 100 --output benchmark.json
uv run python benchmarks/capture_overhead.py --output .timeglass/capture-overhead.json
```

Without the test database URL, PostgreSQL tests explicitly skip. CI is included but not remotely executed. Benchmarks report actual fixture results, not production performance. See [architecture](docs/ARCHITECTURE.md), [compatibility](docs/COMPATIBILITY.md), and [progress](docs/PROGRESS.md).

MIT licensed (© 2026 Chittransh Sharma). See [LICENSE](LICENSE). Third-party packages and container-base licenses remain subject to their own terms; the [dependency metadata inventory](docs/dependency-licenses.json) is not legal clearance.
