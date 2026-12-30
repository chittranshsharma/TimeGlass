# Stage 1: instant start and the hourglass

Date: 30 December 2026. Status: awaiting approval. Branch: `feat/stage-1-instant-start-hourglass`. Target version: 0.2.0.

Items marked **(call)** are design decisions made while writing, not requests from the owner. Everything else was agreed in conversation.

## Why

The owner wants Timeglass to become wider, stronger and much better looking. The first audience is **hiring managers**, who judge a project in about two minutes. Today they cannot start it without Docker or PostgreSQL, and the most impressive result (a bug shrinking from 8 steps to 3) appears as a static row of boxes.

Stage 1 makes Timeglass start with one command and makes that result the centre of the product.

## Where this sits

| Stage | Content | Status |
|---|---|---|
| 1 | Instant start, new look, public demo page | This document |
| 2 | Record the user's own app, compare two git commits | Separate design later |
| 3 | Overlapping requests, databases, more HTTP libraries, grouping, CI use | Separate design later |

## Goals

1. One command starts everything on a machine with no Docker, PostgreSQL, Node or pnpm.
2. The main screen explains the product at a glance: a messy recording narrows to the steps that matter, then widens into proof.
3. A static demo page lets someone try the story without installing anything.

## Success criteria

- On the owner's Windows laptop (no Docker, PostgreSQL or pnpm), the built wheel is installed into a clean environment. One command opens a working dashboard.
- From that dashboard, each of the three samples goes from sample to downloaded, checked test. Each step has one obvious next button.
- The same start check runs in CI on Windows and Ubuntu.
- PostgreSQL and Compose still work for people who configure them.
- The demo page works when served from a subfolder by a plain static file server, with no API.

## Non-goals

- Recording arbitrary apps, comparing git commits, or any new bug type. These are stages 2 and 3.
- Other languages, team accounts, authentication, paid hosting.
- A light theme.
- Any change to how failures are judged or how reduction chooses steps.

## Anti-goals

Stage 1 fails, even if it works technically, in any of these cases:

- The screen shows a number, step or result that did not come from a real run.
- The hourglass is decoration that carries no data.
- The demo could be mistaken for a live service or a production incident.
- Instant start weakens the existing safety rules: loopback only, no automatic trust of imported code, no silent cloud AI.

## Constraints

- Follow `PRODUCT.md` principles. `AGENTS.md` points to `../AGENTS.md` and `../Timeglass-Implementation-Plan.md`; neither file exists on this machine, so their rules could not be read.
- Keep the dark theme, Public Sans and JetBrains Mono.
- Recording format stays at schema version 1. Existing recordings, results and links must still open.
- Python 3.12+. Core use needs no AI account and no internet after installation.

## Approaches

### Main screen

| Option | Trade-off |
|---|---|
| Time map | Good for exploring and familiar to backend engineers. Resembles many monitoring tools. |
| **Hourglass (picked by the owner)** | Explains the product in seconds and fits the name. Long recordings need grouping. |
| Split run | Clearest proof of a fix. Empty until a fixed version has run. |

The time map and split run become detail views inside the hourglass screen.

### Storage for instant start

| Option | Trade-off |
|---|---|
| **SQLite file (chosen)** | Nothing to install. Job claiming relies on PostgreSQL locking today, so it needs care. |
| Bundled PostgreSQL | Less code change. Heavy download and more to break on Windows. |
| Memory only | Simplest. Recordings vanish on exit. |

A throwaway check on 30 December ran the three existing migrations and the job store on SQLite. Tables, claim, heartbeat, finish and report caching worked with one process. Date handling failed because SQLite returns dates without a time zone. Behaviour with several processes was not tested.

## Part A: instant start

### What the user sees

```
> timeglass up
Timeglass is running at http://127.0.0.1:8765
Recordings: C:\Users\you\.timeglass
Press Ctrl+C to stop.
```

The browser opens by itself; `--no-browser` turns that off. If the port is taken, the next free port is used and printed **(call)**. `--port` sets one explicitly, and then a taken port is an error.

### Rules

- `timeglass up` prepares the database, then runs the API and one worker together. Ctrl+C stops both and leaves no child process behind.
- Every command finds its data the same way, so `up`, `serve`, `worker`, `doctor` and `index-recordings` never disagree **(call)**. With nothing configured, they use a SQLite file and artifact folder in `~/.timeglass`. `TIMEGLASS_DATABASE_URL` and `TIMEGLASS_DATA_DIR` override each of these. This replaces the PostgreSQL address that `serve` assumes today, and the artifact folder that defaults to the current directory. Release notes must say so.
- A configured PostgreSQL URL that cannot be reached is an error, never a silent switch to SQLite.
- `.env` is still read from the current folder first, then from `~/.timeglass/.env`. The trusted-project list stays exactly where it is today, because moving it would change what code is trusted. `doctor` prints the location of each file in use.
- Any command that opens a SQLite file applies pending migrations, including a file set through `TIMEGLASS_DATABASE_URL`. For PostgreSQL, migration stays an explicit command, as today **(call)**. A database newer than the installed version is refused with a clear message.
- One migration history serves both databases, and it ships inside the installed package. `alembic upgrade head` keeps working from the repository and in Compose.
- SQLite supports one worker. A second `up` or `worker` on the same SQLite file stops with a clear message. PostgreSQL keeps multi-worker behaviour.
- Two claims must never return the same job, and an expired worker must never publish a result. This holds on both databases.
- All times are stored and returned as UTC with a time zone.
- Existing `serve` and `worker` commands keep working, with either database.
- `timeglass doctor` reports which database is in use and whether it is healthy.

### Where checks run

- Docker is chosen automatically only when the engine is running **and** the matching runner image is already on the machine **(call)**. Today only the engine is checked, so an instant install with Docker running would fail on its first check.
- Otherwise checks run as local child processes, and the screen says so. This is acceptable because only the built-in samples and explicitly trusted projects can run.
- Timeglass never downloads a runner image by itself. Choosing Docker without the image gives a clear message.
- The runner image version moves to 0.2.0 because replay results gain a field. Older images are not used.

### Packaging

- The wheel contains the built dashboard and the migrations.
- pytest and pytest-asyncio become normal dependencies. "Prepare a test" runs them, and today they install only with the developer tools, so an instant install would fail at the last step.
- CI builds the wheel, installs it into a clean environment on Windows and Ubuntu, starts it with `up`, and runs the existing stack smoke flow against it.
- The wheel is distributed as a GitHub release file, runnable with `uvx --from <release file URL> timeglass up` **(call)**. A PyPI release would shorten this to `uvx timeglass up`; it needs the owner's account and is not part of this stage. Creating the release is the owner's step.

## Part B: the main screen

### Layout

```
+--------------------------------------------------------------------------+
| timeglass      Recordings   Getting started   Settings       Local, SQLite|
+---------------+----------------------------------------------------------+
| Recordings    |  An order was created twice            [ Find the steps ]|
| [search]      |  Sample - recorded 30 Dec, 17:51                         |
|               |                                                          |
| Order twice   |  \  health health health health health order repeat audit /
|  8 > 3 proven |   \                                                  /   |
| Order twice   |    \          health order repeat audit             /    |
|  8 steps      |     \____________________________________________ /      |
| Stock below 0 |                | order repeat audit |                    |
|  8 > 3        |      __________|                    |__________          |
|               |     /  Broken version    |   Fixed version     \         |
| + Try sample  |    /   Same bug          |   Passes             \        |
| Open a file   |                                                          |
|               |  Check [---------o------] 7 of 13: 3 steps left   > Play |
|               |----------------------------------------------------------|
|               |  Time map | Compare | AI explanation | History           |
+---------------+----------------------------------------------------------+
```

### The hourglass

| Region | Shows | Source |
|---|---|---|
| Top | Every recorded step, in order | The recording |
| Narrowing rows | Each time the example got shorter, the steps still left and the check number | The reduction's own check history |
| Neck | The smallest confirmed set of steps | The reduction result |
| Bottom left | Broken version: same bug, or the actual other outcome | Replay of the neck's steps without the fix |
| Bottom right | Fixed version: passes, or the actual other outcome | Replay of the neck's steps with the fix |
| Below | "Download the checked test" | Verified export job |

The bottom always proves **the steps in the neck**, not the full recording **(call)**. "Check the fix" therefore runs the shortened steps against the broken version, then the fixed one. Replays need a way to run a confirmed reduction's steps; today they can only run the full recording. Runs of the full recording stay in History and never fill the bottom.

States:

1. **Recorded only.** The top is full. The rest is an empty outline that says what will appear there.
2. **Shrinking.** Rows appear as checks finish. Removed steps visibly drop away. Progress and Cancel stay visible.
3. **Shrunk.** The neck is filled. A slider and Play button step through every check, including rejected attempts, with a one-line explanation such as "Check 5: without the first order, the bug disappeared, so it stays."
4. **Proven.** Both bottom halves are filled, and the exported test has been checked and can be downloaded.
5. **Confirmed, maybe not the shortest.** When the check limit is reached but the final repeat checks still reproduce the bug, the result is usable, as it is today. The neck says "Check limit reached; a shorter example may exist" and offers to try again with a higher limit. All later steps stay available.
6. **Not confirmed.** For an unstable, cancelled or failed reduction, the hourglass stops at the last real check and says why. It never draws a confident neck, and later steps stay unavailable.

Rules:

- Payload-only simplification does not add a row. It shows as a size change, for example "818 to 365 bytes".
- The reduction must save its check history: for each check, its number, stage, the steps tried, the size and the outcome. It must survive a worker restart. Older results without a history show only the start and end, with "Step-by-step history was not recorded".
- Recording the history must not change which steps are kept or how many checks run.
- Recordings with more steps than fit are grouped: neighbouring steps with the same method and path become one block with a count. If that is still too many, neighbours are bundled into ranges. The failing step always stays separate. Expanding a group lists its steps. The limit is 1,000 steps, and 303-step recordings already exist.
- Each step is a real button. Selecting it opens its details in the time map view and updates the link.

### One next button

The header has one main button that always runs the next useful step: **Run it again**, **Find the steps that matter**, **Check the fix**, **Prepare a test**, **Download the test**. The four-column guide is removed, along with the duplicate buttons in Developer view. Individual actions stay available in a small menu, with the check limit and run location shown in Developer view. **(call)**

### Detail views

- **Time map.** One lane for the app and one per outside service, on a real time axis with a scrubber. Service replies have no recorded timing, so they appear as dots under the request that made them, never as bars. Without recorded times, steps are evenly spaced and labelled "Timing not recorded". Selecting a step shows the existing evidence panel.
- **Compare.** The broken and fixed runs from "Check the fix" side by side, step by step. The first real difference is marked "Runs split here". Differences in generated times and IDs remain visible, but do not count as the split **(call)**: the split is the first step whose status, set of fields or outside calls differ, or else the checked step. Before a fixed run exists, it explains how to get one.
- **AI explanation** and **History** keep their behaviour with the new styling.

To support Compare, a replay result must say which recorded service replies each step used.

### Recording list

Each entry shows its name, time and progress: "8 steps", "8 to 3", or "8 to 3, proven" once state 4 is reached. This separates recordings that share a name. Search and filters stay.

### First launch

An empty workspace shows the three samples as cards. Choosing one records it for real and opens it. Nothing is pre-filled.

### Visual rules

- Dark ground and slate surfaces stay. Sand (`#efc992`) marks steps that matter. Rose marks the failure. Teal marks passing and the main button.
- Amber currently means "caution" and is the same colour as sand. Caution messages become neutral notices with an icon and text **(call)**, so each colour keeps one meaning.
- Colour is never the only signal: labels or icons accompany it.
- Motion only shows real changes: steps dropping, rows arriving, the scrubber. With reduced motion, the final state appears at once.
- The hourglass is the only large visual element. Everything else is quieter than today: fewer borders, one heading level per area.
- It works at 390 px wide without sideways page scrolling, by grouping more steps per block. It is fully usable by keyboard and meets WCAG AA contrast.
- Existing links with `view=timeline`, `view=reduction` and `event=` still open the matching place.
- `DESIGN.md`, `.impeccable/design.json` and `PRODUCT.md` are updated to match.

## Part C: public demo page

- The demo is the same dashboard, built to read saved files instead of the API. It is not a second interface.
- A script records the files from a real local run of all three samples, including job progress and the checked test ZIPs. The demo shows the run date and version.
- A permanent banner says: "Recorded run. Nothing is executing here. Install Timeglass to run it yourself."
- It opens on the duplicate-order sample, plays its recorded shrink once, and rests on the finished hourglass, so a visitor sees the main result without clicking **(call)**. "Start from the beginning" goes back to the recorded-only state for the full click-through. With reduced motion it opens finished.
- Buttons play back the recorded job at its recorded pace. Visitors can speed it up or skip to the end; the real duration is always shown. Importing files, settings changes, cleanup and AI are unavailable and say so.
- It must work from a subfolder such as GitHub Pages. A manually started workflow can publish it. The owner decides when to run it.
- It replaces `docs/walkthrough.html` **(call)**, because two demos would drift apart.

## Documentation

- The README opens with the one command, a new screenshot and the demo link placeholder text "not published yet" until the owner publishes it. Docker and PostgreSQL move lower as options.
- `ARCHITECTURE.md`, `COMPATIBILITY.md` and `PROGRESS.md` describe SQLite mode and list only checks that actually ran. Start time is measured and reported, not promised.

## Testing

- The current PostgreSQL-only repository, API and worker tests also run on SQLite, so they no longer skip on a plain machine. Tests that check real PostgreSQL state stay PostgreSQL-only.
- New backend checks: both-version replay of a reduction, Docker running without the image, claim safety with competing processes on SQLite, UTC times, refusal of a second worker, newer-database refusal, clean shutdown, and reduction history that survives a restart without changing the result.
- Dashboard logic (grouping, history to rows, time map lanes, first difference, next button) gets small tests using Node's built-in test runner, so no new test library is needed **(call)**.
- Browser checks run the full story in the real app for all three samples, at desktop and 390 px, by keyboard and with reduced motion. The demo build gets the same visual check.
- Existing Ruff, mypy, type-check, build and PostgreSQL CI checks stay green.

## Left to the builder

- How the API and worker share or split processes under `up`.
- How SQLite locking is implemented, as long as the claim rules hold.
- How `App.tsx` is split up, how the hourglass is drawn, and exact sizes and grouping limits.
- The saved format of the reduction history and demo files.
- Order of work, provided each part can be reviewed on its own. Suggested: A, then B, then C.

## Needs the owner

- Approval of this document.
- Later, separately: publishing the release, the demo page, and optionally PyPI.
