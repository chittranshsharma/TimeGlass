# Timeglass verification status

Updated: 20 October 2026. Status records observed behavior, not implied completion of the broader blueprint.

## Phase gates

| Phase | Current status |
|---|---|
|0 Contracts/spike | Passed supported native capture/replay with clean memory and real PostgreSQL state |
|1 Persistence/boot | Native migrations, artifacts, API/worker verified; Compose config passed; fresh Docker boot pending |
|2 Capture | ASGI/HTTPX, bounded policies, controls, session ingestion implemented/tested; no production overhead claim |
|3 Replay | Three faulty/fixed fixtures and explicit native custom factory verified; Docker gate pending; generic exception/directDB oracle languages not implemented |
|4 Recovery | Claims/fencing/lease expiry, cancellation, bounded subprocesses and resumable checkpoints tested; Docker crash/orphan gate pending |
|5 Reduction | Request/payload reduction, dependency preservation, repeated checks, cache/budget resume tested |
|6 Export | Standalone faulty-fails/fixed-passes; fresh environment and custom source export verified |
|7 Dashboard | React production build; browser capture/replay/reduce/download/fixed/reload flows verified; desktop/mobile inspected |
|8 AI | Groq live model discovery and validated explanation passed; persistent cache verified; Ollama contract/error paths tested, live model pending |
|9 Demo | Three synthetic defects and fixed revisions tested; local benchmarks available; no public static walkthrough/deployment |
|10 Hardening | Import/hash/buffer/quota/redaction/GC tests, lockfiles/docs/scripts; release image/fresh-machine gates remain open |

## Latest checks

- Python lint and strict mypy passed (19 source modules).
- 57 pytest tests passed with the actual migrated disposable PostgreSQL database. One upstream Starlette/httpx TestClient deprecation warning remains.
- Frozen pnpm install, strict TypeScript check and production Vite build passed.
- Real browser: recorded a fresh8-action capsule, replayed the failure, minimized to3 actions, downloaded a reduced regression ZIP, checked fixed revision, and verified results survive reload.
- Live Groq `openai/gpt-oss-20b`: structured evidence report passed. Initial invalid output was rejected; schema now enumerates valid action IDs. Second queued explanation used the persisted cache.
- Desktop1440px/mobile390px full-page screenshots inspected; mechanical design detector returned no findings. Design finish review is in-thread (no separate reviewer tool available).
- `scripts/stop-local.ps1` followed by `scripts/start-local.ps1` successfully restarted this checkout's API and worker; migrations/readiness passed and recordings/jobs were preserved.
- Native Python source distribution and wheel built successfully. These package the backend/runtime; the dashboard is built separately from source or included by the application Docker target.
- Browser-downloaded reduced ZIP independently produced faulty exit1 and fixed exit0. Keyboard event deep link survived reload. Imported303-action synthetic capsule rendered at most16 timeline rows. Going offline then reconnecting preserved stored reduction/export state; final console had no errors/warnings.
- Dependency metadata inventory generated (55 installed Python and103 JavaScript entries) in `docs/dependency-licenses.json`; this is not legal clearance/container OS inventory. Release license review remains open.
- Source and production dashboard scanned against the configured key: no credential matches; `.env` remains ignored.
- Compose config validates without printing interpolated credentials. Docker image metadata resolved, but no image build/container success claimed.

## Environment and safety

Repository: `C:\Users\chitt\Documents\Codex\2026-10-20\m\timeglass`.
Local UI: http://127.0.0.1:8765. Portable PostgreSQL17.6 on127.0.0.1:55432, metadata DB `timeglass`, disposable test DB `timeglass_test`. Loopback trust auth is development-only. API/worker read ignored `.env`; the user key is not printed, committed or sent to replay children. Runtime DBs, logs, captures, exports and browser artifacts are ignored.

## Accepted external blockers

1. Docker Desktop/CLI installed, engine unavailable: Windows/WSL Virtual Machine Platform/firmware virtualization needs the user's restart/setup. User asked to postpone this gate. Run `scripts/verify-docker.ps1` afterward; do not mark isolation/Compose startup verified before then.
2. User has no local Ollama model and asked to finish other work. No model downloaded. Install/select a model later for the live provider gate. No cloud fallback.

## Remaining blueprint scope, not hidden as complete

Generic exception and direct database oracle adapters, nested JSON-path assertions, arbitrary custom Docker project images, resource-aware scheduling, all planned incident filters, production capture overhead measurement, automatic export verification jobs, static public walkthrough and full release/license review are not completed release gates. Core supported workflows are usable; this is not a universal recorder or shared authenticated service. No remote publication, paid service, OS feature change or reboot was performed. Measured synthetic results and method are recorded in `BENCHMARKS.md`.
