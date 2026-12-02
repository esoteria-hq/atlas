# atlas/api/: what the desktop talks to

The rules every change to a method, an event, a route or a page's read keeps, a checklist for
adding a method or an event, then a map: one line per topic, naming the file that holds its
detail. Read the rules before you touch anything in `atlas/api/`, and open the topic's file before
you change that topic.

## The wire

- Every Atlas request, response and event is a Pydantic model in `contracts/` with `extra="forbid"`
  (`tests/api/test_contracts_forbid_extra.py`, which also walks every model a field holds, nested,
  in a list or in a union, and lets off only the provider envelopes it names). Signed external
  provider envelopes (Gmail's Pub/Sub, Graph, Linear, Slack) validate the fields Atlas consumes and
  ignore unrelated provider extensions; they never grant routing or execution authority. Their
  fixtures follow the vendor's real wire shape, not the shape the code expects.
- Name unions and literal sets with `type X = ...` so they reach TypeScript by name: no check.
- After changing a contract run `uv run python scripts/gen_contracts.py`: it rewrites
  `desktop/src/contract/generated.ts`, and `tests/scripts/test_gen_contracts.py` fails while that
  file is stale.
- The gateway's account answers (`AccountView`, `PlanView`, `BillingView`,
  `AccountSignOutResult`, `InviteView`) reach the desktop and the website through generated
  guards: a model one reaches may hold only what those checks cover (no defaults), or the
  generator raises. A guard refuses a missing field or an unknown word, so deploy order and the
  minimum client version matter for those five.
- The tools may not import the API: import-linter's "Only the CLI imports the API"
  (`pyproject.toml`) fails it. So `contracts/vault.py` subclasses `atlas.vault_entries`, and the
  vault tools check the same shapes.

## Methods, routes and sockets

- A method is declared once, in its area's `contracts/registry_<area>.py`, and answered once, in
  its handler module's `*_ANSWERS` tuple (the checklist below). A name declared twice raises, and
  the engine refuses to start, naming the method, when an answer is for a method no registry
  lists, or a method is answered twice or not at all. That a method is answered in its own
  area's tuple: no check (answers are pooled, so another area's tuple starts too).
- HTTP routes are added by each area's own module (`add_voice_routes`, `add_sign_in_routes`,
  `linear_events.add_routes`…, called from `app_routes.py`); `routers/` holds only its planned first
  line.
- A handler raises `RpcError(code, message)` to refuse, with codes from
  `contracts.rpc.RpcErrorCode`. A request's answer is sent before any event it causes:
  `method_answers.after_the_answer` runs a step once it is, where `call_soon` runs before the
  answer to a request carried out under its request key.
- `auth.RequireProfileToken` refuses, with a 401 before the handshake, any socket without the
  profile's token: a route never checks the token itself.
  `tests/api/test_auth.py::test_every_route_and_socket_refuses_a_request_without_the_profiles_token`
  fails any route or socket the app serves that answers a request with no token, bar those a browser
  or a provider reaches, each named there with how it checks itself; a route that also checks the
  token passes it. `/ws` and `/voice/dictate` accept through `auth.accept_with_bearer`, which echoes
  the `atlas-bearer.<token>` subprotocol the desktop offers.
- Every method that changes something runs once per request key: its params extend `Keyed`
  (`contracts/request_keys.py`). `tests/api/test_every_change_carries_a_request_key.py` fails a
  method that is neither keyed, a read it names, a lease, nor one with an id of its own
  (`docs/adr/2026-11-09-one-request-key-per-user-intent.md`).
- Live per-session state lives in one place, `live_sessions.py`.
- Tests build clients with `tests/api/rep_client.py`, which stores and sends a token; the `client`
  and `rpc` fixtures (`tests/api/conftest.py`) use it.

## Followed pages

A client takes a page that `pages.changed` named as one it needn't ask again until told, so a
followed page's read is watched in `page_changes.py` as it answers, never by some of its rows, or
its window keeps old data. Compare by a page's inputs only when they cover everything its read
shows and nothing in it changes with the clock. A page whose rows another part of the engine
changes gets its own watched rows there. No check holds this.

## The engine's own work

- A new piece of the engine's own work is one `Concern` in `own_work`'s list, in the place it
  should start and run; an optional one (only `atlas serve` runs it) is also a name in
  `own_work.OwnWork`, which tests ask for with `create_app(own_work=)`. A new client is a `Concern`
  in `_services` with its `needs`, never a line in `create_app`'s lifespan, which only starts and
  stops `EngineWork`. `tests/api/test_engine_lifespan.py` fails an `httpx` client the app leaves
  open once it stops, or one its lifespan opens outside `EngineWork`; it sees no other kind of
  client.
- A tick is tested by calling it with a moment, no engine boot (`tests/api/test_engine_ticks.py`);
  a job's worker by its `look` on a clock the test moves (`tests/api/test_upkeep_jobs.py`).
- A new long-lived loop starts through `BackgroundLoops.start` (a one-off task through
  `OneOffTasks.spawn`), never a bare `create_task`: `scripts/check_background_tasks.py` (in
  `scripts/check python-static`) fails a `create_task`, `ensure_future`, `run_coroutine_threadsafe`
  or `TaskGroup` in `atlas/` outside the two owners, or an import renaming one, unless its
  `EXCEPTIONS` lists the function with how many tasks it starts and why. It sees no other way of
  starting one (`gather`, `shield`, an anyio task group, a thread). A loop guards what one pass does
  so a bad item doesn't restart it, and must survive being cancelled at any wait, as the engine
  stops it that way: no check of either.

## Where behaviour is defined

- Task, approval and computer behaviour: `docs/specs/2026-10-10-atlas-task-runtime.md` and
  `.scratch/cloud-computer-reliability/spec.md`. The controlling action policy:
  `docs/specs/2026-10-15-requested-work-autonomy.md`
  (`docs/adr/2026-10-15-requests-authorize-ordinary-work.md`): outbound communication, sharing
  and campaign sends need their own card; protected and unknown effects keep review or refusal;
  a protected login needs Take over and Hand back. Routine configuration and execution delivery:
  `docs/specs/2026-10-11-routine-chat-and-results.md`.
- The pattern source is Hermes: `tui_gateway/AGENTS.md`, `tui_gateway/contracts/`.

## Adding a method or an event

In order. Each step says what fails when it is skipped, or "no check" where only review holds it.
A method in an existing area touches its models, its area's `registry_<area>.py` and its handler
module, and nothing else in the engine; a new area also joins its tuples in `registry_methods.py`
and `area_handlers.py`, and a read a followed page shows is watched in `page_changes.py` (step 7).

1. Its params and result, or an event's payload, are models in `contracts/` with
   `extra="forbid"` (`tests/api/test_contracts_forbid_extra.py`).
2. A method that changes something takes params that extend `Keyed`; one that only reads is named
   in that test's `READS` (`tests/api/test_every_change_carries_a_request_key.py`).
3. A constant naming it with its models and doc in its area's `contracts/registry_<area>.py`
   (`MAC_APP_GRANTS_LIST = MethodContract("mac_app_grants.list", Params, Result, "…")`), listed in
   that file's tuple (`MAC_APP_GRANT_METHODS`), which `registry_methods.py` joins with `by_name`:
   a name declared twice raises.
4. `answered_by(MAC_APP_GRANTS_LIST, listing)` in its handler module's `*_ANSWERS` tuple
   (`method_answers.py`), which pyright checks against the contract's params and result; a new
   area's tuple goes in `area_handlers.py`. Start refuses an answer for a method no registry
   lists, and a method answered twice or not at all; that it sits in its own area's tuple: no
   check.
5. An event is assembled in `contracts/registry.py`, a session's in `EVENTS` and a profile event
   (news about the profile as a whole, not a session) in `PROFILE_EVENTS`. No check beyond step 6.
6. `uv run python scripts/gen_contracts.py` (`tests/scripts/test_gen_contracts.py`).
7. A read a followed page shows is watched in `page_changes.py` as it answers (Followed pages,
   above): no check.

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
- `docs/guides/api/rounds.md`: Rounds, the upkeep before each, and how an Open item's check is
  scheduled.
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

A topic's detail goes in its file, never here; a new topic is a new file in `docs/guides/api/` with
a line in the map. `scripts/check_docs.py` fails a topic file no guide names and a pointer outside
`.scratch/` to one that doesn't exist. This guide and each topic file are capped at 10,000 words
(`scripts/check_changes.py`); a topic file past it splits by topic. Why a guide holds only rules and
a map: `docs/adr/2026-11-14-a-guide-holds-rules-and-a-map.md`. Where a guide's words go:
`CODING_STANDARDS.md`, Definition of done, item 4.
