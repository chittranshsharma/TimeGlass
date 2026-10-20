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
| Oracle | Explicit status + top-level response JSON field failure/healthy values | Generic exception/stack-signature, nested JSON-path and direct database assertion languages remain unimplemented; built-in DB invariants use audit responses |
| Native execution | Bounded child process, cancellation, timeout, restricted inherited environment | Trusted code retains host permissions; not a sandbox |
| Docker | Resource/network restrictions, owned-label cleanup, command-contract tests | Live engine/image checks pending virtualization; custom Docker adapters rejected |
| Jobs | SKIP LOCKED, leases/fencing/heartbeat, bounded reclaim, checkpoints, SSE, cancellation | At-least-once; no mid-request resume, shared auth or resource-aware multi-host scheduling |
| Reduction | Dependency closure, repeated checks, cached candidates, persisted budgets, JSON simplification | Locally reduced, not globally minimal; no arbitrary schema inference |
| Export | Built-ins and allowlisted native adapter sources; faulty fails/fixed passes without server | Extra custom dependencies supplied by owner; download generates ZIP, not automatic clean-install verification job |
| Dashboard | Search/list, virtualized timeline, evidence, replay/fix/reduce/export, history, AI, settings, mobile | Basic search rather than all planned filters; no team/auth mode |
| AI | Explicit off/Groq/Ollama, schema/evidence checks, discovery, persistent queued cache, bounded429 retry | Groq live verified; Ollama HTTP contract only; local model must support schema |
| Storage | Atomic SHA256 artifacts, 8MiB decompression bound, quota/lock, reference-safe dry-run GC | No remote store; no automated deletion of referenced capsules |

Tested: Windows, Python 3.12.14, Node 24.21.0, pnpm 11.25.0, PostgreSQL 17.6, Chromium. Exact dependencies are in `uv.lock` and `pnpm-lock.yaml`. Other operating systems/browsers and fresh-machine Docker startup remain unverified.

Imports are data-only and never register executable factories. Registry/source paths are trusted configuration. Code is not safe merely because it runs inside Docker. Local API is unauthenticated and must stay loopback-only.
