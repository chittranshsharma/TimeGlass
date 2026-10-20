# Implementation decisions

## One repository, explicit modules

Python modules under `src/timeglass` implement contracts, SDK, policies/controls, project trust, fixtures, replay, execution, minimization, artifacts, PostgreSQL jobs, exports, AI, CLI and API. `apps/web` is React/TypeScript/Vite with TanStack Query, Radix tabs, Lucide and local fonts. These are not separately deployed microservices. The API serves the production dashboard on one local origin.

## Evidence is not machine execution recording

Capture preserves bounded JSON, sequential action/prerequisite order, HTTPX boundary recordings, existing trace IDs and explicit time/UUID hooks. A capsule is data, never setup instructions. Playback matches scoped dependency occurrences and cannot fall back to live HTTPX calls. Arbitrary OS scheduling, processes, streaming and database snapshots are outside the contract.

## Trusted execution and fresh state

Worker replay runs in a deadline-bounded subprocess with minimal inherited environment. Built-ins reset memory or an owned PostgreSQL schema per attempt. Custom factories require explicit local trust and own their reset/teardown. Docker runner adds non-root/read-only/network-none/resource controls without host mounts; live verification awaits host virtualization. API never receives a Docker socket. Native execution is not isolation from malicious code.

## Durable metadata, immutable payloads

PostgreSQL owns capture sessions, capsule references, leased jobs, event cursors and report cache. SHA256-addressed compressed files own capsule payloads. Writes are atomic and quota-locked. Filesystem/DB publication is not one transaction; unreferenced artifacts can be previewed and safely collected after an age grace period. Referenced capsules are preserved.

Jobs use SKIP LOCKED claims, expiring ownership tokens, heartbeat, bounded reclaim and fenced finalization. Minimization reserves attempts/checkpoints before execution so a crash does not reset budget. Completed candidates and stages resume after reclaim. One interrupted request may rerun: semantics are at least once, not transactional execution. Cancellation terminates current child execution; Docker cleanup verifies the exact run's ownership label.

## Explicit failure oracle and honest reduction

An action's status and top-level JSON field must match the declared failure or healthy values. An unrelated500 or missing field is not a fix. Delta debugging preserves prerequisite closure, accepts only the same target failure, then simplifies JSON and performs repeated final clean checks. Cached candidates and input/config hashes protect resume. Budget exhaustion and unstable/incomplete captures remain visible. No claim of proven root cause/global minimality.

## UI follows authoritative jobs

TanStack Query reads persisted state; SSE invalidates query results and reconnects, with polling fallback. Hash navigation preserves event/view selection. The timeline renders a bounded row window. JSON/AI content is text, not executable HTML. Refresh reconstructs jobs from PostgreSQL. Keys never enter browser responses or bundles.

## Optional explanation, not AI-controlled replay

Off, Groq and loopback Ollama are explicit. Evidence is redacted/bounded; structured schemas constrain fact references to captured action IDs and validation rejects inventions. Successful queued reports persist by evidence/settings/prompt version.429 retries respect delays within bounded cancellable waits; longer waits fail cleanly. No tools, automatic fixes, cloud fallback or paid-plan changes.

## Export and reproducibility

ZIPs contain scenario, minimal source runtime, pinned direct requirements, regression assertion and documentation. Built-in faulty/fixed tests run without API access. Native custom exports carry only explicitly allowlisted safe source paths. Application-specific third-party dependencies remain the owner's responsibility. Lockfiles govern application installs; actual compatibility limits are in COMPATIBILITY.md.
