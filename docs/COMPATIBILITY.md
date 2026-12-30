# Supported behavior and trust boundaries

| Area | Implemented | Remaining limits |
|---|---|---|
| Targets | Duplicate webhook, timeout retry, inventory oversell; explicit native custom ASGI factory | No automatic arbitrary-repository adapter |
| Capture | Sequential ASGI JSON; HTTPX tee; bounded/redacted sessions; idempotent ingestion | Streaming/binary/general concurrency not replayable; incomplete state surfaced |
| Policies | Header allowlist, normalized secret fields, dotted JSON paths/wildcards, buffer/body/action/dependency/tape bounds | No universal secret detector; owners must exclude sensitive free text |
| Correlation | Existing OpenTelemetry trace context | No collector/exporter or execution inferred from spans |
| Nondeterminism | Opt-in time/UUID tapes with consumption checks | No process-memory, OS scheduling or arbitrary randomness hooks |
| Dependencies | Scoped ordered HTTPX JSON recordings, timeout/connect errors; no live fallback | Other clients, raw sockets, queues unsupported |
| State | Fresh memory or owned PostgreSQL schema; trusted custom factory teardown | No production snapshot reconstruction |
| Oracle | Explicit response status/field, dotted JSON and JSON Pointer, normalized exception type/application frames, and named trusted fixture assertions; healthy values are checked | Named state checks require an explicitly registered trusted callback; no arbitrary imported SQL or code, and no universal failure identity |
| Native execution | Bounded child process, cancellation, timeout, restricted inherited environment | Trusted code retains host permissions; not a sandbox |
| Docker | Verified with 0.1.0, not yet rerun with 0.2.0: live pinned runner, three faulty/fixed fixtures, resource/network restrictions, exact workspace/job/lease cleanup, real worker kill/reclaim during Docker minimization | Custom Docker adapters rejected; publication-time worker kill remains open |
| Start | `timeglass up` with SQLite; nothing else to install | One worker per SQLite file; loopback only |
| Jobs | Exclusive claims on SQLite and PostgreSQL, leases/fencing/heartbeat, bounded reclaim, checkpoints, SSE, cancellation | At-least-once; no mid-request resume, shared auth or resource-aware multi-host scheduling |
| Reduction | Dependency closure, repeated checks, cached candidates, persisted budgets, JSON simplification | Locally reduced, not globally minimal; no arbitrary schema inference |
| Export | Built-ins and allowlisted native adapter sources; standalone faulty/fixed checks; worker verifies and stores the exact exported ZIP before guided download | Uses installed verification dependencies in an isolated directory, not a fresh dependency install; owner supplies extra custom dependencies |
| Dashboard | Guided plain-language workflow with developer view, hourglass with every check, time map, side-by-side runs, metadata and outcome filters, evidence, checked export, history, AI, settings, mobile | No team/auth mode; custom apps show their routes instead of plain-language step names; replies from other services have no recorded timing |
| AI | Explicit off/Groq/Ollama, schema/evidence checks, discovery, persistent queued cache, bounded429 retry | Groq live verified; Ollama HTTP contract only; local model must support schema |
| Storage | Atomic SHA256 artifacts, 8MiB decompression bound, quota/lock, reference-safe dry-run GC | No remote store; no automated deletion of referenced capsules |

Tested with 0.2.0: Windows 11, Python 3.12, Node 24.16.0, pnpm 11.25.0, SQLite and Chromium. Tested with 0.1.0 only: PostgreSQL 17.6, Docker Engine 29.9.1 and a local Compose stack. Exact application dependencies are in `uv.lock` and `pnpm-lock.yaml`. The wheel was installed and used in a clean environment on Windows; CI is configured to repeat that on Windows and Ubuntu but has not run for 0.2.0. Other browsers remain unverified.

Imports are data-only and never register executable factories. Registry/source paths are trusted configuration. Code is not safe merely because it runs inside Docker. Local API is unauthenticated and must stay loopback-only.
