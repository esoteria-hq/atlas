# atlas/api/: what the desktop talks to

The rules every change to a method, an event, a route or a page's read keeps, what adding a
method touches, then a map: one line per topic, naming the file that holds its detail. Read the
rules before you touch anything in `atlas/api/`, and open the topic's file before you change that
topic.

## The wire

- Signed external provider envelopes never grant routing or execution authority, and their
  fixtures follow the vendor's real wire shape, not the shape the code expects.
- The generated guards on the gateway's account answers (`AccountView`, `PlanView`,
  `BillingView`, `AccountSignOutResult`, `InviteView`) refuse a missing field or an unknown word,
  so deploy order and the minimum client version matter for those five.

## Methods, routes and sockets

- That a method is answered in its own area's handler module: no check (answers are pooled, so
  another area's tuple starts too).
- A route or socket never checks the profile's token itself; `auth.RequireProfileToken` does.
- Live per-session state lives in one place, `live_sessions.py`.

## Followed pages

A client takes a page that `pages.changed` named as one it needn't ask again until told, so a
followed page's read is watched in `page_changes.py` as it answers, never by some of its rows, or
its window keeps old data. Compare by a page's inputs only when they cover everything its read
shows and nothing in it changes with the clock. A page whose rows another part of the engine
changes gets its own watched rows there. No check holds this.

## The engine's own work

- A new piece of the engine's own work is one `Concern` in `own_work`'s list, in the place it
  should start and run, and a new client of any kind is a `Concern` in `_services`, never a line
  in `create_app`'s lifespan (`tests/api/test_engine_lifespan.py` sees only `httpx` clients).
- A tick is tested by calling it with a moment, no engine boot (`tests/api/test_engine_ticks.py`);
  a job's worker by its `look` on a clock the test moves (`tests/api/test_upkeep_jobs.py`).
- A loop guards what one pass does so a bad item doesn't restart it, and must survive being
  cancelled at any wait, as the engine stops it that way: no check of either.

## Where behaviour is defined

- Task, approval and computer behaviour: `docs/specs/2026-10-10-atlas-task-runtime.md`. The
  controlling action policy: `docs/specs/2026-10-15-requested-work-autonomy.md`
  (`docs/adr/2026-10-15-requests-authorize-ordinary-work.md`): outbound communication, sharing
  and campaign sends need their own card; protected and unknown effects keep review or refusal;
  a protected login needs Take over and Hand back. Routine configuration and execution delivery:
  `docs/specs/2026-10-11-routine-chat-and-results.md`.

## Adding a method or an event

A method in an existing area touches its models in `contracts/`, its area's
`contracts/registry_<area>.py` and its handler module's `*_ANSWERS`, and nothing else in the
engine; a new area also joins its tuples in `registry_methods.py` and `area_handlers.py`. The
tests and start-up name each piece of a method left out, but one: a read a followed page shows is
watched in `page_changes.py` as it answers (Followed pages, above), and no check holds that.

## Map

Each topic's detail, moved from this guide unchanged. A method's topic is the file its area or
page names: `rg -l '<method>' docs/guides/api`, by the method's name or its module's, finds it.

- `docs/guides/api/contracts.md`: contract models and the generator, methods and handlers, profile
  events and `pages.changed`, HTTP routes and the `/ws` dispatch, the user's own methods and
  Forget everything, the token on sockets, request keys, invalid params.
- `docs/guides/api/sessions.md`: the turn state, live and stored sessions, message files,
  `prompt.submit`, corrections, `on_screen`, Stop, history, SendToUser and the Status line, the
  event vocabulary, replay.
- `docs/guides/api/compose.md`: `compose.submit` and `compose.app_act`.
- `docs/guides/api/screen.md`: `screen.open`, the Screen's socket, Screen requests and Hand back.
- `docs/guides/api/devices.md`: the Mac route, a Device's line, dictation, reading coverage.
- `docs/guides/api/rolodex.md`: the Rolodex's pages and methods, `rolodex.changed`, its readings.
- `docs/guides/api/engine-work.md`: `create_app` and shutdown, compatibility, crash reports, the
  engine's own work, background loops, one-off tasks, `atlas serve`.
- `docs/guides/api/auto-review.md`: Settings → Auto-review, the "Add rule?" and Auto Review cards,
  permission levels and draft modes, `auto_review.numbers`.
- `docs/guides/api/memory.md`: What Atlas knows: its reads, edits, Forget and markers.
- `docs/guides/api/trail.md`: What Atlas did: `trail.list`, seen rows, dismissed cards.
- `docs/guides/api/approval-cards.md`: one reply card per thread, review cards and their kinds on
  the wire, Launch and Finance cards, card reliability.
- `docs/guides/api/money.md`: `worth.tally` and `financial.summary`.
- `docs/guides/api/prospect-lists.md`: `prospect_list.list` and `prospect_list.rows`, the lists
  Atlas fills as Sales' list view reads them.
- `docs/guides/api/atlas-balance.md`: the Atlas balance (Stackless) and `balance.read`, Sales
  quotes, the business address, retained campaigns.
- `docs/guides/api/connections.md`: sign-ins and keys, the Connectors page, switched-off apps, API
  connectors, hosted MCP and MCP App cards, GitHub, Notion, Obsidian, Linear, Figma, public
  research.
- `docs/guides/api/calendar.md`: the calendar's methods, recordings, page asks.
- `docs/guides/api/published-files.md`: `artifact` reads, Drive files, Canvas sources, shares.
- `docs/guides/api/routines.md`: routine configuration, suggestions, memory, teaching, automatic
  routines, event routines and custom workflows, Routine Delete.
- `docs/guides/api/briefs.md`: brief workflows, post-meeting admission, page suggestions and
  their ground (`page.suggest`), the day's starters (`starters.today`), and the suggestions shown
  and picked (`suggestion.shown`, `suggestion.picked`).
- `docs/guides/api/tasks.md`: the task runtime's specs, compaction, to-do lists, `task.answer`.
- `docs/guides/api/rounds.md`: Rounds, the upkeep before each, how an Open item's check is
  scheduled, and `open_item.list`.
- `docs/guides/api/source-observation.md`: source families, `source.list` and its health, Stuck
  cards and lost access, connection assessment, Slack callbacks, `InstantSources`, source
  recovery, first discovery.
- `docs/guides/api/card-attention.md`: `execution.attention` (Not now, Dismiss, tracking) and an
  `ExecutionCard`'s evidence.
- `docs/guides/api/vault.md`: Settings › Vault and Settings › Secrets.
- `docs/guides/api/skill-review.md`: the weekly skill review.
- `docs/guides/api/bringing.md`: Settings' What Atlas brings you: the Level, writing first's
  hours and number, standing checks, Preferences and lessons on one page.

## Keeping this guide

A topic's detail goes in its file, never here
(`docs/adr/2026-11-14-a-guide-holds-rules-and-a-map.md`); where a guide's words go:
the message `scripts/check_changes.py` gives a guide over its limit.
