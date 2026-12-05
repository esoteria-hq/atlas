# cloud_computer/: the user's task-owned computer service

The rules every change to the service keeps, a checklist for a new route, then a map: one line
per topic, naming the file that holds its detail. Read the rules before you touch the service,
and open the topic's file before you change that topic.

## The project

- The browser driver's modules use browser-use as a driver, never an agent.
- Check this project with `uv run ruff format --check .`, `ruff check`, `pyright`, `lint-imports`
  and `pytest` in `cloud_computer/`; `scripts/check cloud-computer` runs them all. What runs on
  the machine itself is checked by `infra/cloud-computer/conformance/in-docker.sh` (CI's
  `cloud-computer` workflow).
- Tests use local pages and real headless Chrome on isolated task profiles. Externally controlled
  fixture changes use one acknowledged handler per scenario: an acknowledgment must follow every
  state change that scenario requires. The budgets and fault cases the fixtures keep:
  `docs/guides/cloud-computer/checks.md`.

## Requests and routes

- WebSockets pass by `answer_hiding.py`, the outermost middleware, which replaces every held value
  in each JSON answer over HTTP only, so a socket hides any held value itself: no check.
- Session/task identity and execution epoch travel together. Claims and persistent lease fences
  reject superseded, stopped and deleted work. Route authorization precedes resource allocation.

## Privacy and limits

- The credential check (`credentials.py`, `docs/guides/cloud-computer/private-fill.md`): raw
  credentials and screenshots never enter logs or model history. A picture the check passes is
  returned to the caller (`/browser/picture`). No check holds new code to it.
- LinkedIn pacing and daily limits remain per user; background work cannot acquire chat-only
  permissions through delegation.

## A new route's checklist

In order: the steps only review holds. The tests name any other piece a new route leaves out.

1. A model the engine parses by hand gets one full answer in `wire_examples.py`: no check asks a
   new model for one.
2. Its line in `routes.py` uses `_reads` for a browser route that never types, clicks, presses or
   submits, `_acts` or `_browser` for input.
3. What it returns from a page rechecks protection after capture before returning it, as DOM
   results, ordinary pictures and action evidence do
   (`docs/guides/cloud-computer/private-fill.md`); recordings, which check each frame before
   and after it (`docs/guides/cloud-computer/home-folder.md`), and the Screen stream are not
   among them: no check.
4. An input whose outcome the service can't be sure of answers uncertain and is never replayed, as
   clicks, commands, reconnects and dialogs do (their topic files): no check.
5. Its tests (on local pages and real headless Chrome for a browser route), then
   `scripts/check cloud-computer`.

## Where it is written down

Current behavior: `docs/specs/2026-10-10-atlas-task-runtime.md`. Architecture decisions:
`docs/adr/2026-10-10-tasks-own-cloud-browsers-and-displays.md`,
`docs/adr/2026-10-29-sign-ins-are-saved-once-for-every-task.md` (superseding
`docs/adr/2026-10-10-site-sign-ins-are-explicit-private-selections.md`), and
`docs/adr/2026-10-10-native-apps-use-task-private-display-capabilities.md`. Linux
provisioning/conformance lives in `infra/cloud-computer/`. AWS live acceptance remains a separate
authorized run.

## Map

Each topic's detail, moved from this guide. A module's topic is the file that names it:
`rg -l '<module>' docs/guides/cloud-computer` finds it. A module found in none has no detail
beyond its own docstring.

- `docs/guides/cloud-computer/checks.md`: the service's checks and tests: the project's
  boundary, the commands, local pages and real Chrome, and the budgets and fault cases its
  fixtures keep.
- `docs/guides/cloud-computer/routes.md`: the service key, the contracts, the route table and the
  guard, `wire.json` and its examples, `/tasks/stop` and `/tasks/delete`.
- `docs/guides/cloud-computer/browser-proxy.md`: the browser proxy, the Cloud route and the Mac
  route, Web Bot Auth signing, the tunnel's frames and `/tunnel`, the user's clock and the clock
  and languages a Chrome keeps.
- `docs/guides/cloud-computer/browser-driver.md`: the driver's folders and the firewall,
  `browser.py` and the driver's parts, a task's Chrome (its pool, replacement, freezing and idle
  closing), `chrome.py`'s environment and caches, operation deadlines and recovery, ReadySession's
  reconnect.
- `docs/guides/cloud-computer/browser-input.md`: typing and pointing like a person, pixel
  observations and clicks, field edits, input references, click modes, `checked`,
  `/browser/select`, held presses, and canvas, range and slider paths.
- `docs/guides/cloud-computer/parked-page.md`: DOM snapshots over vision, action evidence and
  sends, how Enter is read and focus in frames, parking and a Parked page's send, show and
  release, its ownership and expiry, with upload selection, native selection and pointer
  checks.
- `docs/guides/cloud-computer/take-over.md`: human-control holds, site holds while the user holds
  Take over, and the private page check's reattach of a lost Chrome driver, before action
  evidence, pictures, scripts, native apps and Hand back.
- `docs/guides/cloud-computer/challenges.md`: CAPTCHAs and Cloudflare checks, their counts and
  outcomes by route, the tries before Take over.
- `docs/guides/cloud-computer/private-fill.md`: credential checks and their retries, the Private
  fill, held fills and hidden answers, the preflight, a one-time card's checkout.
- `docs/guides/cloud-computer/saved-sign-ins.md`: password managers' state and fills, Saved
  sign-ins: loading, writing back, merging and the carry-over from older profiles.
- `docs/guides/cloud-computer/home-folder.md`: the Home folder and task folders, the old task
  folders, deleting a task, the trash, one writer per file, safe file opening (`files.py`),
  uploads, what commands can't read, no Projects, the move-in and its skill packages, storage,
  recordings' per-frame privacy checks and their `control` answer, saved captures, repository
  transfers, and the cloud capabilities spec.
- `docs/guides/cloud-computer/commands.md`: managed commands and their receipts, the sandbox, CLI
  logins, the user's secrets in a command, `/terminal/status`.
- `docs/guides/cloud-computer/coding-jobs.md`: Atlas's coding agent (OpenCode) and its jobs, and
  the user's own coding agents, Claude Code and Codex.
- `docs/guides/cloud-computer/native-apps.md`: native observations, the apps and their defaults,
  the Dock, a Chrome window seen natively, a refused Dock launch.
- `docs/guides/cloud-computer/idle-hibernation.md`: real use and the idle-sleep hold, EC2
  hibernation and cold restore, a fresh guard's start, task cgroups, GUI apps' idle drain
  (`native_idle.py`), `resume_gate.py`'s trusted-time checks, command deadlines across sleep,
  resume checks and their budget.
- `docs/guides/cloud-computer/teaching.md`: Teach Atlas's demonstrations and the Screen's routes.
- `docs/guides/cloud-computer/feeds.md`: `/feeds/read` and the feed modules.
- `docs/guides/cloud-computer/downloads.md`: task downloads and their observer, download file
  names and `/downloads/status`, the click's download wait, attachment copies (with
  MoveInHistory and WaitForPage), file retrieval from a page and the public resource reader,
  File System Access pickers.
- `docs/guides/cloud-computer/this-computer.md`: `serve --this-computer`, Atlas's Chrome on a
  Self-hosted Atlas's own computer: browser only, its user agent, the addresses its proxy
  admits, the routes it refuses, and Take over showing its Chrome in a window.
- `docs/guides/cloud-computer/browser-observers.md`: new tabs, native dialogs and modal privacy,
  pre-action observation and outcome reading (`browser_operations.py`), owned teardown
  (`async_cleanup.py`), regions, diagnostics and their cap.
