# Contracts, methods and the socket

How a request, its answer and an event are declared and carried: contract models and the generator, methods and their handlers, profile events and followed pages, HTTP routes and the `/ws` dispatch, the user's own methods (`rep.get` to `rep.forget`, Forget everything among them), the token on sockets, request keys and invalid params. Moved from `atlas/api/AGENTS.md`, which keeps the rules every change here needs.

- Every Atlas request, response and event is a Pydantic model in `contracts/` with `extra="forbid"`.
  Signed external provider envelopes (Gmail's Pub/Sub, Graph, Linear, Slack) validate the fields
  Atlas consumes and ignore unrelated provider extensions; they never grant routing or execution
  authority. Their fixtures follow the vendor's real wire shape (Gmail's push `historyId` is a
  JSON number), not the shape the code expects.
  Name unions and literal sets with `type X = ...` so they reach TypeScript by name. Say what a
  field means on the wire in its `Field(description=...)`, never a `#` comment: the generator
  writes it, and each model's and method's whole docstring, into the desktop's types. A contract
  module's own upper-case int or str constant reaches the desktop by its name, with the `#` comment
  right above it as its doc; two modules with a constant of the same name stop the generator, so
  name it for its module. After changing
  a contract run `uv run python scripts/gen_contracts.py`: it rewrites
  `desktop/src/contract/generated.ts`, and `tests/scripts/test_gen_contracts.py` fails while that
  file is stale. It also writes a guard for each of the gateway's account answers (`AccountView`,
  `PlanView`, `BillingView`, `AccountSignOutResult`: `isAccountView`…, from
  `desktop/src/contract/guards.ts`), which the desktop and website read them through; a model it
  reaches may hold only what those checks cover (no defaults), or the generator raises. A guard
  refuses a missing field or an unknown word, so deploy order and the minimum client version
  matter for those four (`docs/adr/2026-10-25-the-desktop-checks-the-gateways-account-answers.md`).

- WebSocket JSON-RPC methods and events are assembled in `contracts/registry.py`. A method is
  declared once, in its area's `registry_<area>.py`: a constant naming it with its models and doc
  (`MAC_APP_GRANTS_LIST = MethodContract("mac_app_grants.list", Params, Result, "…")`), listed in
  that file's tuple (`MAC_APP_GRANT_METHODS`), which `registry_methods.py` joins with `by_name`
  (`registry_types.py`; a name declared twice raises). `DEVICE_METHODS` is declared the same way.
  The handler module that answers the method lists `answered_by(MAC_APP_GRANTS_LIST, listing)` in
  its `*_ANSWERS` tuple (`method_answers.py`), which pyright checks against the contract's params
  and result; a new area's tuple goes in `area_handlers.py`. So adding a method touches its
  models, its area's `registry_<area>.py` and its handler module, and nothing else in the engine;
  the generator also writes from it the `RpcMethods`, `EventPayloads` and `ProfileEventPayloads`
  maps, `RPC_ERROR_CODES` and the generic request, answer and event types (`SessionEvent`,
  `ProfileEvent`; `EventFrame`, `ProfileEventFrame` and `ServerFrame`, every frame the engine
  sends, come from `contracts/rpc.py`), and the `BEARER_SUBPROTOCOL` prefix from
  `atlas/bearer.py`.

- Profile events (`PROFILE_EVENTS`: news about the profile as a whole, not a session) carry
  `{type, payload}` with no session and no sequence number, and are never replayed: a client
  reads again when it reconnects. `LiveSessions.tell_every_client(payload)` sends one to every
  client connected, on the loop; `rolodex.changed` goes only to the clients following the
  Rolodex (`rolodex_changes.py`, in `docs/guides/api/rolodex.md`). `routines.changed` and `connections.changed`
  (`page_changes.py`, a loop of its own beside the pass loop: `create_app(own_work={"page_changes"})`, which `atlas
  serve` asks for; tests opt in) go to every client within about a second of a change to the rows
  Routines, or the pages resting on the connections (Connectors, Calendar), show, whoever made it
  (a run ending in the worker, a fix, a sign-in finished in the browser), so an open page reads
  again rather than until a reload. The same loop sends
  `pages.changed` naming each followed page that moved, each compared as its reads answer
  (`cards`: `execution.list`; `documents`: `document.list`; `connections`: `connector.list` and
  `connection.list`; `money`: `financial.summary` and `worth.tally`; `routines`: `routine.list`,
  built without its memory write; `rolodex`: the folder's newest commit and the first fill, which
  is everything `rolodex.pages` shows; `model`: `model.health`, which changes only when the model
  problem is raised or cleared, never on a retry; `browser`: `browser.health`, read at every look,
  as the installer and the engine's client change it beside the database; `trail`: `trail.list`'s newest page and every page of its
  unseen results, every 10 s; `calendar`: this month as `calendar.list` answers, every 30 s), and every client hears it
  first as it connects, naming every page followed (`LiveSessions.first_tell`); a client takes a
  page named there as one it needn't ask again until told, so a followed page's read must be
  watched here as it answers, never by some of its rows, or its window keeps old data
  (`docs/adr/2026-11-10-the-engine-tells-the-desktop-what-changed.md`). It looks while a client is
  connected (`LiveSessions.has_clients`), and once as the engine starts, which doesn't wait for it.
  Each cadence's pages (`_Looks`) are looked at on a loop of their own, one look at a time, so a
  slow provider holds back no other page and no pass. A page is one of three kinds: `_Stored` is
  read on the loop's thread through a `query_only` connection per look, with an optional `settle`
  written on the loop first; `_Served` is asked on the loop; `_Provided` is asked on the loop within
  `PROVIDER_WITHIN` seconds, only while a client is connected. A look that can't read a page keeps
  its last answer, and its next readable look is told. A provider problem carried in the answer
  (`calendar_problem`) is part of what the page shows. The first word (`LiveSessions.first_tell`,
  asked as each client connects) waits for the first look at the start pages, and a client
  connected sooner hears it then. Compare by a page's inputs only when they cover everything its read shows and nothing in
  it changes with the clock. A page whose rows another part of the engine
  changes gets its own watched rows there.

- `browser.health`, the health line's read of a Self-hosted Atlas whose own Chrome can't start:
  `why`, `fix` and the `command` to run (Atlas's install command unless the note names
  another), from `browsing_place.chrome_cant_start`; all null wherever a cloud computer browses.
- `model.health`, the health line's read of a model nobody can call, reports only a raised problem
  (`model_holds.raised`): at once when a run the user started met it, else once a model call
  failed a minute or more after it was first met (`docs/guides/harness/transport.md`). Its
  `allowance_used` is true when the problem is an invited guest's used-up Model allowance, so the
  line offers Start a plan
  (`docs/adr/2026-11-25-the-builder-enforces-a-free-weeks-model-allowance.md`); for any other
  problem its `fix` says whose it is: `yours` where Atlas's key can't stand in
  (`model_keys.atlas_stands_in`: the own-key Plan, or no gateway naming a Plan and no model key in
  the key file, a self-hosted Atlas), where only the user's key or subscription in Settings ›
  Model carries Atlas on, else `ours`.

- HTTP routes are added by each area's own module (`add_voice_routes`, `add_sign_in_routes`,
  `linear_events.add_routes`…, called from `app_routes.py`). WebSocket methods dispatch from a table in `ws.py`
  (`/ws`, JSON-RPC 2.0; `HANDLERS` is built at import from the areas' answers
  (`area_handlers.AREA_ANSWERS`) and ws.py's own by `answered_by_name`, which refuses to start the
  engine, naming the method, when an answer is for a method no registry lists, or one is answered twice or not at all;
  `tests/api/test_ws_methods.py` calls every method over the socket): a handler raises `RpcError(code, message)` to refuse, with codes from
  `contracts.rpc.RpcErrorCode`. A request's answer is sent before any event it causes. Each
  request is answered in its own task, started eagerly: one that doesn't wait is answered
  before the next frame is read, as if inline, and a correction waiting for the run holds up
  nothing else on the socket. `ping` is answered at once, mid-run too: it is the desktop's
  heartbeat. The user's own methods are in `rep_handlers.py` (`registry_rep.py`): `rep.get`
  serves the user's name (`store.users_name`: `rep_name` in `config.yaml` once the user names
  themselves, else the name of the Account they signed in to Atlas with, which the gateway names
  in `x-atlas-account-name` on each request it forwards with the token and `sign_in_name.py` keeps
  (`store.sign_in_name`; none without a gateway), never a connected mailbox's, the name every
  prompt gives Atlas too), that
  mailbox, every address that is the user (`addresses`: `rolodex_people.rep_addresses`, each
  connection's and the aliases found, which a meeting's guest list leaves out), their devices,
  newest first (each with `signed_in_as`, the
  gateway Device whose key its device line last came through, from the `x-atlas-device` header
  only the gateway sets; the Account's own list is the gateway's, `contracts/account.py`), and the
  user's time zone with
  the Device it came from (`timezone {name, device_id}`, null until one says; the device line
  sets it); `rep.rename` (1 to 60 characters) and `rep.forget_device` change them;
  `rep.business_address` and `rep.save_business_address` read and save the user's business address
  (`docs/guides/api/atlas-balance.md`).
  `feedback.send` (`feedback_handlers.py`, `contracts/feedback.py`) keeps the few words the user
  writes in Tell us, 1 to 2,000 characters under its request key, in the profile's `feedback`
  (`store.guest_feedback.tell_us`), where the builder reads them for Esoteria
  (`docs/adr/2026-11-25-a-guests-feedback-reaches-the-developer-through-the-builder.md`).
  `rep.export` gives every session the user had with Atlas (chats and Compose; a meeting's page asks
  are the meeting's) as they saw it, with the memory (USER.md, MEMORY.md, Your voice) and the
  Rolodex's files as they stand, without their history (`rolodex`,
  `rolodex_forget.exported_files`), and every Glance kept, by the user's day, the newest day first
  and each day's in the order taken (`glances`, `ExportedGlanceDay`, `glances.by_day`);
  Atlas's own finished work expires on a loop of the engine's own work (`own_work`,
  `finished_work_expiry.keep_expiring`, a minute after start, then hourly, every few seconds
  while a full pass went): each session `finished_work.expired` names (Atlas started it, its
  work all ended over 30 days ago, nothing the user can still see or act on names it: a card
  waiting, shown or on the Trail, never one never shown; a notice not yet delivered; a routine's
  newest 50 runs, which its history lists) goes as `session.delete` does
  (`task_cleanup.forget_session`). First (`finished_work.outlive`) its source is kept by id, its
  Rolodex readings' endings on their rows, its routine runs' in `expired_routine_runs`, and its
  worth research's source
  material emptied (refs kept), so a memory line's origin and What Atlas did's Rolodex and routine
  rows read as before. The same pass forgets the starts of up to 100 runs of Atlas's own work
  ended over 7 days ago (`finished_work.starts_due`, `traces.forget_starts`; one that failed or
  was flagged keeps its start as long as its work); then the freed pages go back to the disk.
  `rep.forget` (Forget everything; turned down before it began, as already running, with work
  that wouldn't stop or a memory file it can't read, it answers `NOTHING_CHANGED`, 4016) holds every start of new work (`forget_hold.holding`: what <!-- allow-word: rep -->
  comes meanwhile waits, then starts), stops every background loop where it waits until it ends
  (`BackgroundLoops.paused`, so none keeps what it read before) and cuts off the memory upkeep's run going
  (`memory_upkeep.cut_off`, so a pass waiting on its model keeps nothing, and is due after)
  and empties the memory first, with the memory log, Archived
  memory and memory's `.bak` drift copies (one it can't read leaves everything), then Your voice.
  Then the store forgets the rest (`store.forget_everything`): each store declares its own step
  next to its SQL (`FORGETTING`), run phase by phase (`forgetting.Phase`: routine memory before
  the sessions; the sessions every store names, the user's chats and page asks, the drafts asked
  for from a page, the Rolodex's readings, Wake-ups, Coordinator runs, rounds and first
  discovery; the words they leave, every Glance among them (the two hourly jobs' marks over them kept, as a `seq` is never used again); each card's worth research last of the words; then Traces and
  the upkeep's progress). What each table holds of the user's words, and what happens to it, is
  one ledger, `store/forget_everything_tables.py`, which a test checks against every table in the
  schema: a migration adding a table adds its fate there. This handler is the store's `Stopping`:
  a session goes as `session.delete` takes it (`task_cleanup.forget_session`, its work at work
  stopped, a Wake-up's or first discovery's cards with it), and an Open item's check routine as
  `routine.delete` deletes it. Last, every session left (a brief's, a routine run's) has its
  frozen prompt built again (`Agent.rebuild_prompts`, one look over the skill folders for them
  all), so none keeps a copy of the memory or the Rolodex's index (about 0.9 s for 200 sessions,
  3.7 s for 1,000). Kept: routines, suggestion dismissals, cards but a Wake-up's or first
  discovery's, each card's worth and the month's money
  (`docs/adr/2026-10-31-forget-everything-takes-atlass-wake-ups.md`), meetings and their
  write-ups, the brief switches and who is Left out, kept by their handles alone so Atlas never
  writes to them; the result's `kept_left_out` says how many, which Privacy's toast tells the
  user, and `sessions` how many of the user's own went. Pressing it again ends the same
  (`docs/adr/2026-11-05-forget-everything-is-declared-by-the-stores.md`).

- `/ws` and `/voice/dictate` accept through `auth.accept_with_bearer`, which echoes the
  `atlas-bearer.<token>` subprotocol the desktop offers (a browser-style client drops a
  connection whose server echoes none). By then `auth.RequireProfileToken` has refused, with a
  401 before the handshake, any socket without the profile's token, as a subprotocol or an
  `Authorization` header: a route never checks the token itself.

- Every method that changes something runs once per request key (`request_keys.py`): its
  params extend `Keyed` (`contracts/request_keys.py`), and `ws._answer` hands a keyed request to
  `answer_once`, which stores the key before the handler runs (`store/answered_requests.py`) and
  how it ended after. The store holds an HMAC-SHA256 of the method and params under the
  profile's own secret (`credentials/request-keys.key`, `local_secrets.py`), never the params or
  the answer, which can carry a pasted secret or words the user had Atlas forget; the first
  answer is kept in memory for fifteen minutes (`RequestsGoing`); Forget everything empties
  what is kept, all but its own answer. The same key sent again (a second press,
  a Try again, a reconnect) gets that answer and runs nothing; one still running is waited for;
  one sent with other params, going or stored, is refused; one a restart cut off is refused
  `OUTCOME_UNKNOWN` (4013), one done before a restart or before Forget everything
  `ALREADY_ANSWERED` (4014), each saying why and never run, and one refused before a restart or
  before Forget everything is refused again saying which (-32602), so the desktop lets its key
  go. A handler that breaks, and Forget everything run again under its key
  (`RUN_AGAIN_WHEN_UNKNOWN`): the rule is the ADR's 2026-11-19 amendment
  (`docs/adr/2026-11-09-one-request-key-per-user-intent.md`). `session.create` is the one keyed method that stores nothing: under a key it makes the
  chat that key names, the same each time, after a restart too (`NAMED_BY_THEIR_KEY`), so a
  background ask sent again goes on in its chat and its message runs once under its own id. While Forget everything runs a new
  key waits to be accepted (`RequestsGoing.forgetting`). The work runs in its own task, so it
  finishes when its socket closes. `request.status {request_key}` answers `done`, `refused`,
  `unknown` or `not_received`, once it knows. A request with no key runs as it comes, from a
  desktop built before keys or one that found this engine takes none.
  `tests/api/test_every_change_carries_a_request_key.py` fails a method that is neither keyed,
  a read it names, a lease (`notification.claim`, polled every five seconds: a repeat finds its
  notices leased and gets them once the lease ends), nor one with an id of its own
  (`prompt.submit`, `approval.decide`, `calendar.create`, `recording.register`)
  (`docs/adr/2026-11-09-one-request-key-per-user-intent.md`).

JSON-RPC contract parameter validation returns `INVALID_PARAMS` with actionable custom validator
guidance, or plain guidance for a declared top-level field (`rpc_errors.py`). Nested/union errors collapse
to that field; mapping keys and schema branch labels never enter the reply. Collection limits
on a declared top-level field retain only the numeric minimum/maximum and fixed item guidance,
not Pydantic's context, collection type or actual input count. It
does not expose Pydantic model names, submitted input values/types, error codes or documentation
links. Validation itself is unchanged; invalid input never reaches the handler or provider.
