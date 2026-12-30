# Implementation decisions

## One repository, explicit modules

Python modules under `src/timeglass` implement contracts, SDK, policies/controls, project trust, fixtures, replay, execution, minimization, artifacts, database jobs, exports, AI, CLI and API. `apps/web` is React/TypeScript/Vite with TanStack Query, Radix tabs, Lucide and local fonts. These are not separately deployed microservices. The API serves the production dashboard on one local origin. The wheel includes the built dashboard and the migrations.

`timeglass up` binds its port first, then runs uvicorn in the main thread and one worker in a background thread with its own event loop. Every check is still a separate child process. Stopping cancels the worker task, which kills the running check, so the job resumes from its last checkpoint on the next start. A deliberate stop does not count as one of a job's three attempts; a crash does. If an upgrade changed how checks run, the search starts again instead of mixing results.

## Evidence is not machine execution recording

Capture preserves bounded JSON, sequential action/prerequisite order, HTTPX boundary recordings, existing trace IDs and explicit time/UUID hooks. A capsule is data, never setup instructions. Playback matches scoped dependency occurrences and cannot fall back to live HTTPX calls. Arbitrary OS scheduling, processes, streaming and database snapshots are outside the contract.

## Trusted execution and fresh state

Worker replay runs in a deadline-bounded subprocess with minimal inherited environment. Built-ins reset memory or an owned PostgreSQL schema per attempt. Custom factories require explicit local trust and own their reset/teardown. The live-verified Docker runner adds non-root/read-only/network-none/resource controls without host mounts. API never receives a Docker socket. Native execution is not isolation from malicious code.

## One repository class, two databases

SQLite is the default and needs no setup; PostgreSQL is used when `TIMEGLASS_DATABASE_URL` names it. One migration history serves both. SQLite transactions start with `BEGIN IMMEDIATE`, so claiming a job is exclusive even between processes, and a file lock allows one worker per database file. That lock is also what makes it safe to release a stopped worker's lease at once instead of waiting for it to expire. PostgreSQL coordinates any number of workers through SKIP LOCKED. All times are stored and returned in UTC.

## Durable metadata, immutable payloads

The database owns capture sessions, capsule references, searchable recording metadata, leased jobs, event cursors and report cache. SHA256-addressed compressed files own capsule payloads and checked exported ZIPs. Writes are atomic and quota-locked. Filesystem/DB publication is not one transaction; unreferenced artifacts can be previewed and safely collected after an age grace period. Referenced capsules and exports are preserved.

Jobs use exclusive claims, expiring ownership tokens, heartbeat, bounded reclaim and fenced finalization. Minimization reserves attempts/checkpoints before execution so a crash does not reset budget. Completed candidates and stages resume after reclaim. One interrupted request may rerun: semantics are at least once, not transactional execution. Cancellation terminates current child execution; Docker cleanup checks the workspace, job, lease, and exact run label before removal.

## Explicit failure oracle and honest reduction

A response predicate checks status and a top-level, dotted, or JSON Pointer field against declared failure or healthy values. An exception predicate compares type and normalized application frames, excluding messages, paths, and line numbers. A fixture predicate invokes a trusted, pre-registered named state assertion; imported capsules cannot register code. An unrelated 500 or missing field is not a fix. Delta debugging preserves prerequisite closure, accepts only the same target failure, then simplifies JSON and performs repeated final clean checks. Cached candidates and input/config hashes protect resume. Budget exhaustion and unstable/incomplete captures remain visible. No claim of proven root cause/global minimality.

Each check's number, stage, kept steps, size, outcome and duration are saved with the checkpoint. Recording this history does not change which steps are kept or how many checks run. A check interrupted by a crash leaves a gap in the numbers.

The **comparison** job runs the shortened steps against the broken version and then the fixed one. A recording counts as proven only when a comparison and a checked export both belong to its latest reduction.

## UI follows authoritative jobs

TanStack Query reads persisted state; SSE invalidates query results and reconnects, with polling fallback. Hash navigation preserves event/view selection. `apps/web/src/story.ts` turns saved jobs into what the hourglass shows. It is pure and tested with results recorded from the three samples. One main button always offers the next useful step. Plain-language evidence is the default; developer view reveals route and JSON detail. JSON/AI content is text, not executable HTML. Refresh reconstructs jobs from the database. Keys never enter browser responses or bundles.

## The recorded demo

`scripts/record_demo.py` runs all three samples through a real local Timeglass and saves the results. `pnpm --filter @timeglass/web build:demo` builds the same dashboard to read those files instead of the API. A permanent banner says that nothing is executing. Playback follows the recorded duration of every check. The build works from any folder of a plain file server. `.github/workflows/demo.yml` can publish it to GitHub Pages, but only when the owner starts it.

## Optional explanation, not AI-controlled replay

Off, Groq and loopback Ollama are explicit. Evidence is redacted/bounded; structured schemas constrain fact references to captured action IDs and validation rejects inventions. Successful queued reports persist by evidence/settings/prompt version.429 retries respect delays within bounded cancellable waits; longer waits fail cleanly. No tools, automatic fixes, cloud fallback or paid-plan changes.

## Export and reproducibility

ZIPs contain scenario, minimal source runtime, pinned direct requirements, regression assertion and documentation. Built-in faulty/fixed tests run without API access. A verification worker unpacks the exact ZIP in a temporary directory, runs the test once per revision with a minimal environment, validates the intended outcomes, and publishes those same bytes for download. Native custom exports carry only explicitly allowlisted safe source paths. Application-specific third-party dependencies remain the owner's responsibility. Lockfiles govern application installs; actual compatibility limits are in COMPATIBILITY.md.
