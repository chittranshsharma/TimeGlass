# Timeglass

**Turn a backend bug into a small test you can rerun.** Timeglass records what an API did when it failed, runs it again and again with steps left out, and keeps only the steps that cause the bug. Then it proves the result: the same steps fail on the broken version and pass on the fixed one, and you download them as a pytest file.

![An hourglass: eight recorded steps narrow to three, then split into a broken version showing the same bug and a fixed version that passes](docs/images/dashboard.png)

Every block, strand and result on that screen comes from a check that really ran. Eight recorded steps went in at the top, 13 checks removed five of them, and the three left at the neck were run against both versions.

## Start it

You need [uv](https://docs.astral.sh/uv/) and, to build the dashboard once, Node 24+ with pnpm 11. No Docker, database server or AI account.

```powershell
uv sync --frozen
pnpm install --frozen-lockfile
pnpm build
uv run timeglass up
```

Your browser opens. Pick a sample bug and follow the one green button: **Run it again**, **Find the steps that matter**, **Check the fix**, **Prepare a test**, **Download the test**.

`timeglass up` runs the dashboard, the API and one worker, and stops them all with Ctrl+C. Interrupted checks continue on the next start. Recordings are saved in `~/.timeglass`. If port 8765 is taken, the next free one is used and printed. Options: `--port`, `--no-browser`.

The wheel contains the built dashboard, so people who install a released wheel do not need Node or this repository: `uvx --from <wheel URL or file> timeglass up`. No release has been published yet. The [recorded demo](docs/ARCHITECTURE.md#the-recorded-demo) has not been published yet either.

## What it can and cannot do

- It records JSON requests to supported Python ASGI apps, plus the replies they get from other services through HTTPX.
- It includes three sample apps with planted bugs: a duplicate order, a retry after a timeout, and overselling stock. Your own app needs a small adapter that you explicitly trust.
- It is **not** a universal production recorder, does not fix code, and does not claim to prove a root cause. [Exact compatibility and limits](docs/COMPATIBILITY.md).
- Everything stays on your computer. The API only listens on this machine and has no login, so never expose it to a network.

![Both runs side by side, with the point where the fixed version first behaves differently marked "Runs split here"](docs/images/compare.png)

<details><summary>On a phone-sized screen</summary><p><img src="docs/images/mobile.png" width="300" alt="The same hourglass at 390 pixels, with similar steps grouped"></p></details>

## Measured on the synthetic fixtures

These are **observed local, sequential in-process results**, not production benchmarks, user productivity estimates, or guarantees for arbitrary applications. Each failure was checked 100 times in a freshly reset fixture; reduction also ran repeated baseline and final checks.

| Synthetic defect | Same failure | Actions kept | Request JSON bytes | Reduction checks | Corrected revision |
|---|---:|---:|---:|---:|---|
| Duplicate order | 100/100 | 8 → 3 | 818 → 365 | 13 | Passed |
| Timeout retry | 100/100 | 7 → 2 | 627 → 218 | 10 | Passed |
| Inventory oversell | 100/100 | 8 → 3 | 718 → 353 | 15 | Passed |

An additional in-process ASGI microbenchmark on the development laptop measured median request latency of **0.425 ms** without capture and **0.551 ms** with capture (**+0.127 ms**). It excludes sockets, dependencies, database and upload; it is not a real-network overhead claim. [Methods, environment and limitations](docs/BENCHMARKS.md).

## Using the dashboard

- **The hourglass** shows each time the example got shorter. Play, or drag the slider, to step through every check, including the ones where leaving a step out made the bug disappear. Long recordings are grouped; select a group to see its steps.
- **Time map** places each step on the recorded time axis, with one lane per outside service. Drag along a lane, or use the arrow keys.
- **Compare** shows the broken and the fixed run step by step and marks the first real difference.
- **History** lists every check. **AI explanation** is optional.
- **Developer view** shows routes, raw JSON, where checks run and the check limit.

Job state survives a refresh or restart. Selected steps and views have their own links. Cancellation, incomplete recordings and unconfirmed results are stated plainly.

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

Use `Recorder`, `CaptureMiddleware`, and `RecordingTransport` from `timeglass.sdk`; ASGI middleware observes requests and the transport tees supported HTTPX interactions. Use explicit sequential action scopes and prerequisites. `CapturePolicy` controls allowed headers, secret fields/JSON paths and limits. Time/UUID hooks are opt-in; see `timeglass.controls`. **How it works** in the dashboard contains an SDK example.

Replay requires a trusted local context-manager factory with signature `factory(transport=..., fixed=..., controlled=...)`, yielding an ASGI app and resetting/tearing down its fixture state. Register executable configuration locally, never in a shared capsule:

```powershell
uv run timeglass trust-project my-fixture --factory my_adapter:fixture --source C:\path\to\project --export-file my_adapter.py
```

See `tests/test_projects_storage.py` for a custom adapter and portable export example. Only allowlisted source files enter custom exports; install the application's additional dependencies separately. Native execution is trusted code, **not a hostile-code sandbox**. Custom Docker adapters are deliberately rejected until image integration is verified.

For built-in database-backed fixtures, explicitly set `TIMEGLASS_FIXTURE_DATABASE_URL` to a disposable database ending `_test` or `_fixture`. Each attempt creates/removes its own schema. This does not capture production database state.

## Optional AI

Save `GROQ_API_KEY` in ignored `.env`. Choose Groq and a discovered structured-output-compatible model in the dashboard. Only clicking Explain sends bounded, redacted evidence. Successful reports are cached in the database by evidence/provider/model/prompt version. Rate limits receive bounded cancellable retries; long provider delays fail cleanly without retrying early. No automatic provider switch or paid upgrade. Your provider account's limits still apply.

For Ollama, [install Ollama](https://docs.ollama.com/quickstart), download a local model, and start its loopback server. Select **Ollama** and a discovered model in the dashboard. No model is installed automatically. `OLLAMA_BASE_URL` defaults to `http://127.0.0.1:11434`; only loopback HTTP endpoints are accepted. Use native mode for host Ollama: container loopback does not address the host. Timeglass uses Ollama's native [`/api/tags`](https://docs.ollama.com/api/tags) and [`/api/chat` structured output](https://docs.ollama.com/capabilities/structured-outputs), not a cloud fallback.

Both providers validate against the same report schema. Facts must cite existing action IDs; invalid output is rejected. AI cannot execute fixes or decide replay outcomes. Ollama request/response contracts are tested, but **live local-model output has not been verified** because no model is installed on this machine. Compatibility can vary by local model/runtime.

## PostgreSQL instead of SQLite

SQLite supports one worker, which is enough for one person. For several workers, set `TIMEGLASS_DATABASE_URL` in `.env` to a local PostgreSQL database, then:

```powershell
uv run alembic upgrade head
uv run timeglass serve
# In a second terminal:
uv run timeglass worker
```

SQLite files are migrated automatically. PostgreSQL is only migrated by the command above, and an unreachable PostgreSQL is an error, never a silent switch to SQLite. `timeglass doctor` shows which database, artifact folder and settings file are in use.

**Upgrading from 0.1.0:** with nothing configured, 0.1.0 used PostgreSQL and a `.timeglass/artifacts` folder in the current directory. 0.2.0 uses `~/.timeglass`. Set `TIMEGLASS_DATABASE_URL` and `TIMEGLASS_DATA_DIR` to keep using the old location. Docker checks need the runner image rebuilt as `timeglass-runner:0.2.0`.

## Docker

To run the whole stack with PostgreSQL in containers: `docker compose up --build -d`, then open http://127.0.0.1:8765. `docker compose down` keeps its data volumes.

Checks run in Docker only when the engine is running and the runner image is already built. Timeglass never downloads an image by itself. **Docker and Compose were last verified with 0.1.0; the 0.2.0 changes have not been run in Docker yet.**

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

With 0.1.0, the verification script passed with Docker Engine 29.9.1. It checks three faulty/fixed scenarios, cancellation, and lease-scoped cleanup. The separate Compose smoke script checks capture, replay, minimization, fixed revision, and the saved verified export. The optional crash script terminates only the worker it starts; it requires a migrated disposable database whose name ends in _test. For the default port, stop native API/worker first and omit TIMEGLASS_PORT. These scripts do not modify Windows features or reboot.

Docker replay uses no network, read-only filesystem, non-root image, CPU/memory/PID limits, dropped capabilities and no host mounts/socket. API receives no Docker socket. Compose's worker executes child processes inside its worker container; per-replay Docker requires the native host worker with engine access. These modes have different isolation. Never use broad Docker prune commands for cleanup.

## Verify and benchmark

```powershell
uv run ruff check src tests scripts
uv run mypy src
uv run pytest -q
pnpm typecheck
pnpm --filter @timeglass/web test
pnpm build
# Installs the wheel in a clean environment and completes the whole story:
uv run python scripts/verify_wheel.py
# Records the static demo again from real runs, then builds it:
uv run python scripts/record_demo.py
pnpm --filter @timeglass/web build:demo
uv run python benchmarks/run.py --defect duplicate --attempts 100 --output benchmark.json
uv run python benchmarks/capture_overhead.py --output .timeglass/capture-overhead.json
```

Database tests always run on SQLite. To run them on PostgreSQL too, set `TIMEGLASS_TEST_DATABASE_URL` to a migrated, disposable database whose name ends in `_test`; the tests clear it. Benchmarks report fixture results, not production performance. See [architecture](docs/ARCHITECTURE.md), [compatibility](docs/COMPATIBILITY.md), and [progress](docs/PROGRESS.md).

MIT licensed (© 2026 Chittransh Sharma). See [LICENSE](LICENSE). Third-party packages and container-base licenses remain subject to their own terms; the [dependency metadata inventory](docs/dependency-licenses.json) is not legal clearance.
