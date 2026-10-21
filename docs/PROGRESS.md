# Timeglass verification status

Updated: 21 October 2026. A phase is complete only when its stated acceptance gate has been observed.

## Phase gates

| Phase | Observed status | Next gate |
|---|---|---|
| 0 Contracts and spike | Supported capture, fresh fixture state, and repeatable failures passed | Expand adapters only with conformance tests |
| 1 Persistence and boot | Native startup and migrations passed; Compose API, worker, PostgreSQL, and migration service booted; artifact hashes checked | Fresh-machine installation remains unverified |
| 2 Capture | ASGI/HTTPX capture, controls, idempotent ingestion, bounds, redaction, completeness, and an ASGI JSON microbenchmark passed | Measure dependency capture and actual network/server overhead before production claims |
| 3 Replay | Three faulty/fixed fixtures passed in native and live Docker runs; nested JSON/JSON Pointer, normalized exception evidence, and trusted named state assertions tested | Test additional custom Docker application images before claiming support |
| 4 Recovery | Leases/fencing, checkpoints, cancellation, exact workspace/job/lease cleanup, and a real worker kill/reclaim during Docker minimization passed | Kill during artifact publication still needs a separate gate |
| 5 Reduction | Request/payload reduction, prerequisite preservation, repeated checks, cache, and budget resume passed | Broader property and performance coverage |
| 6 Export | Standalone faulty-fails/fixed-passes bundle passed; queued verification runs both revisions and saves the exact checked ZIP | Fresh environment on another machine |
| 7 Dashboard | Guided plain-language flow, developer view, filters, virtualized timeline, browser Docker replay/reduction/fix/verified download passed | Cross-browser and wider accessibility review |
| 8 AI | Groq live report/model discovery/cache passed; Ollama native `/api/tags` and `/api/chat` JSON-schema contract/error paths tested | User has no local model; live Ollama gate remains open |
| 9 Demo | Three synthetic bugs, fixed revisions, replay/reduction measurements, ASGI capture microbenchmark, actual dashboard screenshots, and offline prerecorded walkthrough passed | Broader real-network/server/load measurements |
| 10 Hardening | Import/hash/quota/redaction/GC, bounded execution, lockfiles, migrations, Docker restrictions and local restart passed; project MIT license added | Fresh-machine quickstart, full third-party/container license review, release image/tag |

## Latest checks

- With TIMEGLASS_TEST_DATABASE_URL pointed at the migrated disposable timeglass_test database: **70 pytest tests passed**, one upstream Starlette/httpx deprecation warning. This includes a named assertion against freshly reset real PostgreSQL state. Ruff and strict mypy passed (20 source modules).
- The production dashboard passed TypeScript typecheck and the Vite build.
- The Docker verification script built the pinned runner; three faulty/fixed scenarios, cancellation, expired-lease cleanup, active-lease preservation, other-workspace preservation, and no leftover runner all passed on Docker Engine 29.9.1.
- A separate live crash script killed its own worker after three checkpointed Docker reduction checks in the disposable test database, expired that job lease, then resumed it under a second ownership token. It finished with three retained steps and no owned containers left. Publication-time kill is a separate untested case.
- The Compose stack booted at port 8766 with API, verification worker, migration service, and PostgreSQL. The stack smoke script completed capture → replay → reduce → fixed check → verified export. The exported ZIP came from persisted bytes and contained the regression test.
- The native API/worker at http://127.0.0.1:8765 completed a real browser flow with Docker checks: a new eight-step sample; the same failure; reduction to three steps in 13 checks; the fixed revision passed; the checked ZIP downloaded successfully. At 390px, the page had no horizontal overflow. Desktop and mobile screenshots were inspected.
- Recording metadata migration 0003 is active. Five older recordings were integrity-checked and indexed without rewriting artifacts. Search, project, revision, completeness, date, signature, and recorded outcome filters have integration coverage.
- An alternating in-process ASGI JSON microbenchmark measured 1,000 requests per case on this Windows/Python 3.12.14 laptop: plain p50/p95 0.425/0.859 ms, captured p50/p95 0.551/1.153 ms. Its exclusions and exact method are in docs/BENCHMARKS.md; these are not production numbers.
- Live Groq openai/gpt-oss-20b was previously verified with structured evidence and cached queued results. Ollama has no installed model, per the user's direction.
- Ollama now uses its documented native model listing and chat JSON-schema format. Provider contract tests pass; this does not substitute for a live local-model test.
- README images were captured from the running local React dashboard using the synthetic duplicate-order recording with completed replay, reduction, fixed check, and verified export. The offline walkthrough was opened and interacted with at desktop and mobile widths; it explicitly labels prerecorded fixture outcomes.
- The dependency inventory in docs/dependency-licenses.json does **not** constitute legal clearance or container OS inventory.
- Previous source/build scans found no match for the configured Groq credential. The .env file, runtime databases, logs, browser downloads, and artifacts remain ignored.

## Local environment

Source: C:\Users\chitt\Documents\Codex\2026-10-20\m\timeglass.

Native UI: http://127.0.0.1:8765; portable PostgreSQL 17.6: 127.0.0.1:55432; Docker Compose check: http://127.0.0.1:8766 when TIMEGLASS_PORT=8766 is set. Loopback trust authentication and the unauthenticated API are development-only. Native replay runs trusted code with host permissions; Docker replay from the native worker uses the separate network-disabled runner. Compose's containerized worker uses child processes inside the worker container and has no host Docker socket.

## Remaining gates and scope limits

1. A local Ollama model has not been installed, so live local-LLM output cannot be claimed. Core operation and Groq remain independent of it.
2. A real OS kill/restart during active Docker minimization has passed. A kill exactly during artifact publication remains to be verified.
3. Arbitrary imported repositories and custom Docker adapters are not automatically runnable. A trusted app factory, fixture reset, and compatible image must be supplied and verified.
4. Dependency and real-network capture overhead, machine-readable charts, full dependency/container license review, cross-machine quickstart, and release tagging remain open. The offline walkthrough is committed but not publicly hosted. No production overhead, general reliability, or universal root-cause claim is made.
