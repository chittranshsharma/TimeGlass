# Stage 1: Instant Start and Hourglass Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `timeglass up` starts everything on a plain machine, and the dashboard tells the whole story through a data-driven hourglass, with a static demo build of the same dashboard.

**Architecture:** SQLite joins PostgreSQL behind the existing `Repository`; `up` runs uvicorn in the main thread and one worker in a background thread. The reduction saves a compact check history that a pure TypeScript module turns into hourglass rows. The demo build swaps the `api()` function for one that reads recorded files.

**Tech Stack:** Python 3.12, FastAPI, SQLAlchemy, Alembic, Typer, filelock; React 19, TanStack Query, Radix Tabs, Vite, plain CSS; Node's built-in test runner.

**Spec:** `docs/superpowers/specs/2026-12-30-stage-1-instant-start-hourglass-design.md`

## Global Constraints

- Python 3.12+. No new runtime dependency except moving `pytest` and `pytest-asyncio` into normal dependencies. No new npm dependency.
- Version 0.2.0. Recording format stays `schema_version: 1`; existing recordings, results and links still open.
- Loopback only. No automatic trust of code. No silent cloud AI. Timeglass never downloads a runner image.
- Every number, step or result on screen comes from a real run. Demo banner copy, exactly: "Recorded run. Nothing is executing here. Install Timeglass to run it yourself."
- Dark ground, Public Sans, JetBrains Mono. Sand `#efc992` = steps that matter; rose = failure; teal = passing and the main button; caution = neutral notice with icon. Colour is never the only signal.
- WCAG AA contrast, keyboard operable, reduced motion respected, no sideways page scroll at 390 px.
- How failures are judged and how reduction chooses steps must not change.

## Review Focus

1. A second `timeglass up` while one runs: clear message, first one unaffected (Task 3).
2. Ctrl+C or a crash during a reduction, then restart: the job resumes promptly instead of waiting out a 60 s lease (Task 3).
3. A 303-step recording at 390 px: grouped, failing step separate, no overflow (Task 4, Task 7).
4. A reduction result saved by 0.1.0, with no history: start and end shown with an explanation, no crash (Task 4).
5. A new, longer reduction after "Check the fix": older proof must not appear under the new neck (Task 4).

---

### Task 1: SQLite storage and shared settings

**Files:** Modify `src/timeglass/settings.py`, `database.py`, `cli.py`, `api.py`, `alembic.ini`, `Dockerfile`, `.github/workflows/verify.yml`. Move `migrations/` to `src/timeglass/migrations/`. Test: `tests/conftest.py`, `tests/test_database_api.py`, `tests/test_sqlite.py`.

**Interfaces produced:**
- `settings.home_dir() -> Path` (`TIMEGLASS_HOME` or `~/.timeglass`), `settings.database_url() -> str`, `settings.data_dir() -> Path`.
- `database.migrate(url: str) -> None`; `database.open_repository(url: str | None = None) -> Repository` (migrates SQLite, never PostgreSQL); `Repository.dialect: str`; `Repository.release_running() -> None` (expires running leases; SQLite only).

- [ ] Tests: the `repo` fixture becomes parametrised over `sqlite` (always) and `postgres` (when `TIMEGLASS_TEST_DATABASE_URL` is set). Tests that need real PostgreSQL state use a separate `postgres_repo`.
- [ ] Tests in `test_sqlite.py`: four processes claiming one queued job yield exactly one claim; `job()["created_at"]` ends in `+00:00`; `open_repository` on a file stamped `9999` raises `ValueError` matching "newer"; all commands resolve the same default URL under a temporary `TIMEGLASS_HOME`; `.env` in the current folder beats the one in home.
- [ ] Run; expect failures. Implement: `BEGIN IMMEDIATE` for every SQLite transaction, WAL, foreign keys on, 30 s busy timeout, a UTC date type, dialect-neutral report insert.
- [ ] `alembic upgrade head` from the repository still works. Run the suite; commit.

### Task 2: Check history, both-version check, runner image rule

**Files:** Modify `models.py`, `minimize.py`, `replay.py`, `worker.py`, `api.py`, `execution.py`, `database.py`. Test: `tests/test_story.py`.

**Interfaces produced:**
- `models.Check(number: int, stage: str, steps: list[tuple[int, int]], bytes: int, outcome: Outcome, accepted: bool, ms: float)`; `steps` are inclusive index ranges into the original recording. `Reduction.trail: list[Check] = []`; also exposed as `job["progress"]["trail"]` while running.
- `ReplayResult.used: dict[str, list[str]] = {}` (step ID to recorded reply IDs).
- `POST /api/v1/capsules/{id}/comparisons` body `{source_job, execution}` queues job kind `compare`; result `{source_job, broken: ReplayResult, fixed: ReplayResult, execution}`. `verify_export` results gain `source_job`.
- Capsule summaries gain `reduced_actions: int | None` and `proven: bool`, both about the latest usable reduction.
- `execution.RUNNER_IMAGE = "timeglass-runner:0.2.0"`, `runner_ready() -> bool`; status gains `runner_ready` and `database_kind`.

- [ ] Tests: the duplicate sample's trail has 13 checks, accepted request checks are 4 and 7, final steps are `[(5, 7)]`, and kept steps and attempts equal today's (3 and 13); resuming from a checkpoint keeps earlier trail entries; compare returns `same_failure` and `passed` with `used` showing one reply on the broken repeat order and none on the fixed one; comparison with an unconfirmed reduction is 409; Docker without the image is 409 and `docker_command` contains `--pull never`; summaries mark proof only for the latest reduction.
- [ ] Run; expect failures. Implement. Run the suite; commit.

### Task 3: `timeglass up` and the wheel

**Files:** Modify `cli.py`, `worker.py`, `pyproject.toml`, `apps/web/vite.config.ts`, `Dockerfile`, `scripts/start-local.ps1`, `.gitignore`, `.github/workflows/verify.yml`. Create `src/timeglass/up.py`, `scripts/verify_wheel.py`. Test: `tests/test_up.py`.

**Interfaces produced:** `up.run(port: int | None, browser: bool) -> None`; `up.pick_socket(port: int | None) -> socket.socket`; `worker.sqlite_worker_lock(url: str)` context manager; `worker.run_forever(repo, store)` cancellable. The dashboard builds into `src/timeglass/web/` (ignored by Git, included in the wheel).

- [ ] Tests: `pick_socket(None)` skips a taken 8765; `pick_socket(taken)` raises; a second worker lock raises "already running"; a running job is claimable at once after `release_running()`; `up` as a real subprocess answers `/ready`, finishes a replay, and exits on interrupt with no child left.
- [ ] `verify_wheel.py`: build the wheel, install it in a clean environment, run `up --no-browser` with a temporary home, run `smoke_stack.py`, stop it. CI runs it on `windows-latest` and `ubuntu-latest`.
- [ ] Implement; run; commit.

### Task 4: Story logic (pure TypeScript)

**Files:** Create `apps/web/src/story.ts`. Test: `apps/web/test/story.test.ts`. Add script `"test": "node --test test/*.test.ts"`.

**Interfaces produced:**
- `storyOf(capsule, jobs): Story` with `reduction`, `running`, `comparison`, `verifiedExport`, `reproduced`, `state: 'recorded' | 'shrinking' | 'shrunk' | 'proven' | 'limit' | 'unconfirmed'`. Comparison and export count only when their `source_job` is the latest usable reduction.
- `nextStep(story): 'replay' | 'minimize' | 'compare' | 'export' | 'download' | null`.
- `rowsAt(capsule, trail, check): Row[]` (at most 6 rows; middle rows collapse), `groupSteps(capsule, indexes, capacity): Block[]`, `explainCheck(capsule, trail, number): string`, `firstSplit(capsule, broken, fixed): string`, `lanes(capsule): Lane[]`.

- [ ] Tests with the real recorded sample: rows of 8, 4, 3; `explainCheck` for check 5 says the bug disappeared; 303 steps at capacity 4 give at most 4 blocks with the failing step alone; a result without a trail gives two rows; proof from an older reduction is ignored; the split is the repeated order; each `nextStep` stage.
- [ ] Run; expect failures. Implement; run; commit.

### Task 5: Hourglass screen and new look

**Files:** Create `apps/web/src/Hourglass.tsx`, `Evidence.tsx`, `panels.tsx`, `useWidth.ts`. Rewrite `App.tsx`, `styles.css`; modify `types.ts`, `api.ts`, `language.ts`.

**Design:** steps are blocks inside a drawn glass. A strand runs from each surviving block to the same step in the next row, so kept evidence visibly funnels to the neck and then splits to the two versions. Removed steps drop and fade. Everything else is quiet: one header button, thin top bar, plain recording list.

- [ ] Build the six states, slider with back, forward and Play, a live explanation line, group popovers, and an ordered text list of checks.
- [ ] Header button driven by `nextStep`; small menu for individual actions.
- [ ] Type-check, build, inspect in the browser at 1440 px and 390 px; fix what looks wrong; commit.

### Task 6: Time map, Compare, recordings, first launch

**Files:** Create `apps/web/src/TimeMap.tsx`, `Compare.tsx`. Modify `App.tsx`, `styles.css`.

- [ ] Time map with app and service lanes, dots for untimed replies, one slider that both scrubs and selects; old `view=timeline`, `view=reduction` and `event=` links work.
- [ ] Compare marks "Runs split here" using `firstSplit`. List entries show "8 steps", "8 to 3" or "8 to 3, proven". An empty workspace offers the three samples.
- [ ] Type-check, build, browser check of all three samples; commit.

### Task 7: Demo build

**Files:** Create `scripts/record_demo.py`, `apps/web/src/demo.ts`, `apps/web/public-demo/` data, `.github/workflows/demo.yml` (manual start only). Remove `docs/walkthrough.html`.

- [ ] Record real runs of all three samples, plus their ZIPs. Playback uses each check's recorded `ms`; speed and skip controls; opens finished after one shrink; "Start from the beginning".
- [ ] Serve the build from a subfolder with a plain file server and complete the story; also check a 303-step recording at 390 px in the real app; commit.

### Task 8: Documents and final verification

**Files:** `README.md`, `DESIGN.md`, `.impeccable/design.json`, `PRODUCT.md`, `AGENTS.md`, `docs/ARCHITECTURE.md`, `COMPATIBILITY.md`, `PROGRESS.md`, screenshots.

- [ ] Update to observed facts only. Run Ruff, mypy, pytest, type-check, web tests, build and wheel check. One fresh review of the whole branch; fix confirmed findings; commit.
