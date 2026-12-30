# Timeglass source repository

Read `../AGENTS.md` and `../Timeglass-Implementation-Plan.md` before changing this repository.
Those rules apply to all source, tests, migrations, configuration, and documentation here.

- Consult `docs/PROGRESS.md` for actual phase status and verification blockers.
- Use `uv run ruff check src tests scripts`, `uv run mypy src`, and `uv run pytest -q`.
- PostgreSQL tests require a migrated disposable database whose name ends in `_test`.
- Never run integration-test cleanup against a production or shared database.
- Built-ins: `checkout-v1`, `timeout-v1`, `inventory-v1`. Native custom fixtures require explicit local trust registration. Capsule import never registers executable code.
- Dashboard checks: `pnpm typecheck`, `pnpm --filter @timeglass/web test`, `pnpm build`, and real API/worker browser workflows. `uv run timeglass up` starts both. The build goes to `src/timeglass/web`, which Git ignores.
- `uv run python scripts/verify_wheel.py` checks the packaged product. Never hand-edit `apps/web/public-demo`; `scripts/record_demo.py` records it from real runs.
- Consult `docs/COMPATIBILITY.md` before expanding oracle, adapter or isolation claims.
- Keep container execution and live model checks unverified until they actually run.

