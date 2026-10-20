# Timeglass

Capture a supported backend defect, reproduce it in clean fixture state, shrink the reproducer, and export a standalone pytest regression test. Investigate in a dark React dashboard. Groq and local Ollama are optional; no paid infrastructure is required.

**Working supported release:** three synthetic FastAPI defects, native subprocess replay, request/payload reduction, durable PostgreSQL jobs, capture ingestion, regression exports, and the React investigation dashboard. Live Groq verified. Docker live verification awaits host virtualization; Ollama is contract-tested but awaits an installed model. This is not a universal production recorder. See [compatibility](docs/COMPATIBILITY.md) and [verification status](docs/PROGRESS.md).

## Open this installation

From this repository in PowerShell:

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

1. Select Duplicate webhook, Timeout retry, or Inventory oversell; click **Record example**. These are synthetic defects, not production incidents.
2. Inspect recorded requests, dependency calls, controlled inputs and the explicit failure assertion.
3. Click **Replay failure**. Missing recordings produce divergence rather than live dependency calls.
4. Click **Minimize**; inspect retained/removed actions, request bytes, actual checks and stopping reason.
5. Click **Check fixed revision** to verify the corrected fixture implementation.
6. Download **Export reduced test**. Open the saved reduced capsule to investigate it independently.
7. Optionally choose Groq or Ollama in **AI report**, select a discovered model, and click **Explain**.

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

For Ollama, install your own model and start its loopback server, then choose **Ollama** and that model. No model is installed automatically. `OLLAMA_BASE_URL` defaults to `http://127.0.0.1:11434`; only loopback HTTP endpoints are accepted. Use native mode for host Ollama: container loopback does not address the host.

Both providers use the same validated JSON schema. Facts must cite existing action IDs; invalid output is rejected. AI cannot execute fixes or decide replay outcomes. Schema compatibility depends on the chosen local model/runtime and has not been verified live here.

## Docker after your restart

```powershell
powershell -NoProfile -File scripts/verify-docker.ps1
# Full core stack: stop native services to free port 8765 first.
powershell -NoProfile -File scripts/stop-local.ps1
docker compose up --build -d
```

The verification script builds the pinned runner and checks three faulty/fixed scenarios, cancellation and leftover runners. It has **not passed on this host yet**: WSL virtualization is disabled. It does not modify Windows features or reboot. Compose configuration passed, but image builds/core stack startup await an engine.

Docker replay uses no network, read-only filesystem, non-root image, CPU/memory/PID limits, dropped capabilities and no host mounts/socket. API receives no Docker socket. Compose's worker executes child processes inside its worker container; per-replay Docker requires the native host worker with engine access. Do not assume identical isolation between modes. Never use broad Docker prune commands for cleanup.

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
```

Without the test database URL, PostgreSQL tests explicitly skip. CI is included but not remotely executed. Benchmarks report actual fixture results, not production performance. See [architecture](docs/ARCHITECTURE.md), [compatibility](docs/COMPATIBILITY.md), and [progress](docs/PROGRESS.md).
