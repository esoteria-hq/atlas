# cloud_computer/: the user's task-owned computer service

The rules every change to the service keeps, a checklist for a new route, then a map: one line
per topic, naming the file that holds its detail. Read the rules before you touch the service,
and open the topic's file before you change that topic.

## The project

- This independent Python project never imports the engine: `lint-imports` fails a module of
  `cloud_computer/cloud_computer/` that imports `atlas` by name, at its top or inside a function
  (an `importlib` call passes). The tests are outside that package, and no check holds them to it.
- Only the browser driver and its owned observation, input, lifecycle and SDK adapter modules
  import browser-use; they are a driver, never an agent. `lint-imports` fails any other module of
  the service that imports it by name (an `importlib` call passes). A new driver module joins
  `ignore_imports` in `cloud_computer/pyproject.toml`, and a line there that matches no import
  fails too.
- Check this project with `uv run ruff format --check .`, `ruff check`, `pyright`, `lint-imports`
  and `pytest` in `cloud_computer/`; `scripts/check cloud-computer` runs them all. What runs on
  the machine itself is checked by `infra/cloud-computer/conformance/in-docker.sh` (CI's
  `cloud-computer` workflow).
- Tests use local pages and real headless Chrome on isolated task profiles. Externally controlled
  fixture changes use one acknowledged handler per scenario: an acknowledgment must follow every
  state change that scenario requires. The budgets and fault cases the fixtures keep:
  `docs/guides/cloud-computer/checks.md`.

## Requests and routes

- Every HTTP request requires the service key, which the HTTP guard checks first. WebSockets pass
  by the HTTP guard, so each checks the key itself, as `/tunnel` and `/screen` do:
  `tests/test_routes.py` fails a WebSocket that accepts a caller with no key or a wrong one,
  however it was added, but not `/screen` without its key check, since a caller with no
  ticket is refused there anyway. WebSockets also pass by `answer_hiding.py`, the outermost
  middleware, which replaces every held value in each JSON answer over HTTP only, so a socket
  hides any held value itself.
- Every model-facing request and response is a Pydantic contract: shared identities in
  `contracts_base.py`, browser requests in `contracts_browser_input.py` and browser outcomes in
  `contracts_browser_state.py`, all re-exported by `contracts.py`, except coding jobs'
  (`contracts_coding.py`) and password managers' (`contracts_password_managers.py`), which
  `routes.py` imports itself.
- Session/task identity and execution epoch travel together. Claims and persistent lease fences
  reject superseded, stopped and deleted work. Route authorization precedes resource allocation.
- `routes.py` is the route table: every HTTP route declares there, once, its method, its request
  and answer models and what the guard does with it, and `guard.py` reads only the request's
  route. A new route is declared there before it is served: `tests/test_routes.py` fails a route
  the service serves that the table doesn't declare, and one the table declares that the service
  doesn't serve.
- A browser route is input unless it says it only reads. Input is every route run under the
  browser's control except those `routes.py` declares `control="reads"`, so a new browser route is
  kept off a site the user holds with Take over until it is declared to read. `_browser` in
  `routes.py` makes a route input by default; nothing checks a `Route` written by hand, whose
  default is no control at all.
- Changing a route or a contract means running `uv run python -m cloud_computer.wire` in
  `cloud_computer/` and committing `wire.json`: `tests/test_wire.py` fails when it is stale, a
  route's properties included. The engine reads its route sets from it and holds its pretend
  cloud computer to its schemas.
- Two parts have a twin in desktop main, and each pair passes one example file:
  `public_address.py` and `mac-route/public-address.ts` pass `tests/public_addresses.json`;
  `tunnel_frames.py` and `mac-route/frames.ts` pass `tests/tunnel_frames.json`. Change both sides
  together: `tests/test_public_address.py` and `tests/test_tunnel_frames.py` fail when the Python
  side and its file disagree, and the desktop's own tests read the same files.
- There are no Projects: no route, request field or sandbox mount names one but the move list's
  (`/home/move-in`), and a request carrying `project_ids` or `write_project` is refused
  (`tests/test_home_folder.py` sends both and expects the refusal). `StoragePolicyRequest`'s
  `project_bytes` names no Project: it sizes the disk by its historical name, `/data/projects`
  (`storage.py`). `tests/test_home_folder.py` fails any other route or request field, nested ones
  included, whose name says project; nothing checks a sandbox mount.

## Privacy and limits

- The credential check (`credentials.py`, `docs/guides/cloud-computer/private-fill.md`): raw
  credentials and screenshots never enter logs or model history. A picture the check passes is
  returned to the caller (`/browser/picture`). No check holds new code to it.
- LinkedIn pacing and daily limits remain per user; background work cannot acquire chat-only
  permissions through delegation.

## A new route's checklist

In order. Each step says what fails when it is skipped, or "no check" where only review holds it.

1. Its request and answer models in `contracts.py` or a `contracts_*.py` it re-exports; coding
   jobs' and password managers' modules are imported by `routes.py` itself. A model the
   engine parses by hand gets one full answer in `wire_examples.py`: `tests/test_wire.py`
   fails an example that leaves a field unset, and no check asks a new model for one.
2. A line in `routes.py`'s table (`tests/test_routes.py`): `_reads` for a browser route that never
   types, clicks, presses or submits, `_acts` or `_browser` for input, the table's other helpers
   or `Route` for the rest, with each property the guard reads. An endpoint's annotated body and
   answers are the models its line declares, and the table's own combinations hold, such as a
   GET carrying no body or lease (`tests/test_routes.py`).
3. The handler beside its part's others (a `*_routes.py`, or `app.py`); the guard admits it by
   the table. A WebSocket checks the key itself (`tests/test_routes.py`).
4. `uv run python -m cloud_computer.wire`, then commit `wire.json` (`tests/test_wire.py`). The
   engine's side reads its route sets from it (root `AGENTS.md`, One wire contract).
5. What it returns from a page rechecks protection after capture before returning it, as DOM
   results, ordinary pictures and action evidence do
   (`docs/guides/cloud-computer/private-fill.md`); recordings, which check each frame before
   and after it (`docs/guides/cloud-computer/home-folder.md`), and the Screen stream are not
   among them: no check.
6. An input whose outcome the service can't be sure of answers uncertain and is never replayed, as
   clicks, commands, reconnects and dialogs do (their topic files): no check.
7. Its tests (on local pages and real headless Chrome for a browser route), then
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

Each topic's detail, moved from this guide, with the changes listed in
`.scratch/dune-lockdown/cloud-computer-guide/edits.tsv`. A module's topic is the file that
names it: `rg -l '<module>' docs/guides/cloud-computer` finds it. A module found in none has
no detail beyond its own docstring.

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

## Keeping this guide

A topic's detail goes in its file, never here; a new topic is a new file in
`docs/guides/cloud-computer/` with a line in the map. `scripts/check_docs.py` fails a topic file no
guide names and a pointer outside `.scratch/` to one that doesn't exist. This guide and each topic
file are capped at 10,000 words (`scripts/check_changes.py`); a topic file past it splits by topic.
Why a guide holds only rules and a map: `docs/adr/2026-11-14-a-guide-holds-rules-and-a-map.md`.
Where a guide's words go: `CODING_STANDARDS.md`, Definition of done, item 4.
