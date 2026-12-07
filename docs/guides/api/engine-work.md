# Engine work

`create_app` and shutdown, desktop compatibility and crash reports, the engine's own work as one list, background loops, one-off tasks, `atlas serve` and its token, and the skill library check at start. Moved from `atlas/api/AGENTS.md`.

Startup checks the skill library off the event loop before accepting requests or starting
background work. Recovery and routine rewrites then reuse the admitted package scans.

- `create_app(speech_to_text=, openai=, clock=, language_model=, learn_your_voice=,
  rolodex_check_every=, own_work=)` opens the migrated database (`language_model` replaces
  models.yaml's `llm:`, for the evals' weaker model; `learn_your_voice=False` never learns the
  user's voice, which reads their mail: the tests' `client` fixture turns it off unless a module
  overrides `learns_your_voice`; `rolodex_check_every`, `docs/guides/api/rolodex.md`; `own_work` names the optional
  concerns of the engine's own work it runs (`own_work.OwnWork`; `atlas serve` passes
  `ALL_OWN_WORK`, tests ask for the ones they test): with `memory_upkeep` the hourly memory
  upkeep's job runs (`harness.memory_upkeep`, `upkeep_jobs.py`), and `memory.files`' Facts carry
  its last run as `rewritten_at` and its next as `next_at`; the fixture's
  `app_options` pass more keywords). A collaborator left out is
  built from config and the key file; tests pass fakes (`fake_openai.client()`). On shutdown it
  stops the engine's own work (Engine work, below): the pass loop first, so it stops taking up
  tasks, and the loops beside it, then has every run yield for the restart (`engine_stop.yield_runs`: each
  finishes the step it is on, up to `engine_stop.WAIT_FOR_STEPS`, a minute, its lease renewed
  meanwhile; one still going after that is cancelled and recovers as after a crash), then closes
  the rest of its own work in reverse order (the memory upkeep's run among it, cut off and let
  go), then what the
  work and the requests used (sessions, the one-off tasks, the desk, the clients) and
  the database. `atlas serve`
  runs that yield (`app.state.yield_runs`) before uvicorn closes any connection
  (`engine_stop.serve`), so a step reading on the Mac keeps its line; a correction sent while
  runs yield is refused ("Send it again in a minute"), as taking it would cut a model call short.
  The cloud_computer collaborator comes from config when omitted; cloud ownership and
  durable task recovery start independently of any desktop client.

- Desktop compatibility (`compatibility.py`, `contracts/compatibility.py`): a desktop older than
  the floor gets 426 on HTTP and sockets. The floor is `versions.OLDEST_SUPPORTED` (0.1.10, the
  first public release), or a newer `desktop.min_version`; a configured `desktop.min_version`
  also refuses clients that name no version. Authenticated
  `/health` and `/client/compatibility` remain available, as does what a browser reaches without
  the desktop and the token (`auth.reached_without_the_desktop`: the state-authorized sign-in
  return, an admin link, a provider's event delivery). Health and compatibility report the running release commit.

- Desktop crash reports (`desktop_crashes.py`): `POST /client/crashes` takes one minidump (at
  most 10 MiB, raw bytes) and keeps it 0600 in `paths.desktop_crashes_dir()`, named by the time it
  came and the desktop version that sent it, the newest 50 kept
  (`docs/adr/2026-11-02-desktop-crash-reports-go-to-the-users-own-server.md`).
  It goes through `desktop_uploads.keep_upload`, which makes the folder 0700 even when it was
  already there, and names an upload whose version header isn't one `unknown`. Forget everything
  deletes its files, and those of `paths.desktop_logs_dir()`, where an older Atlas kept the logs
  the user sent (`store.desktop_sends`).

- Debug reports (`debug_reports.py`, `atlas/debug_report.py`): `POST /client/debug-report` (Help,
  Save a debug report…) takes the desktop's log files, gzipped, at most 10 MiB (413 past it, 400
  when not gzip), or an empty body, and `?session=<id>` when the user included the open chat (404
  for a session the engine no longer holds), with `&words=1` when they included its words too.
  It answers with one zip and keeps nothing: README.txt, then the chat. Without its words, its
  newest 500 runs' outlines, oldest first, as `trace.txt` (`trace_view.outline`) and `trace.json`
  (`trace_view.outlined`): each call and tool by name, its timings, cost and error, and nothing
  sent, answered, read or written, since the report goes on a public issue. With its words, its
  newest runs that fit in about 10 MB of Trace (at most 500, each sized
  by `traces.run_size` before it is read) as `trace.txt` (`trace_view.shown`) and `trace.json`
  (`trace_view.exported`), oldest first, with README.txt naming how many of the chat's runs they
  hold; when the newest run alone is past that, `trace.txt` holds it with its middle cut out and
  `trace.json` is left out. Then `desktop.log` (its last 20 MiB), the last 5 MiB of `engine.log` and
  1 MiB of `chrome.log` from `paths.service_logs_dir()` on a Mac (on Linux README.txt names the
  `journalctl` command instead), `install.log` when the installer set this Atlas up
  (`paths.install_log()`), and how many crash reports came in the last 14 days, never the
  reports themselves (a minidump can't be masked). Each text part is masked of
  `paths.key_file()`'s values and by `text_security.redact`, with the user's home folder written
  `~`; a part that would take the zip past 25 MB (GitHub's attachment limit)
  is left out and named in README.txt with why. A long chat's whole Trace runs to hundreds of
  megabytes: read in full, a 300-run chat's report took 90 s and was then too big to keep. The
  Trace is read in a thread, on a read-only connection of its own, and masked a run at a time as
  it is read: read on the event loop, or masked in one piece, it held up the app's other requests
  for 0.7 to 1.9 s when measured. Reading files and zipping run in a
  thread too. It changes nothing, so it takes no
  request key (`docs/adr/2026-12-03-a-debug-report-is-a-file-the-user-attaches-to-an-issue.md`).

- Engine work (`engine_work.py`, `own_work.py`; Glossary: Engine work;
  `docs/adr/2026-11-06-the-engines-own-work-is-one-list.md`,
  `docs/adr/2026-11-09-engine-services-declare-what-they-need.md`): the engine's services (the
  database, the clients, the desk, the agent, the task leases, the sessions, the one-off tasks:
  `own_work._services`) and everything it does on its own are one list, `own_work.concerns`.
  Each `engine_work.Concern` is a name (its `/health` loop name), what it `needs` (other
  concerns, by name), a `start` run once before any loop runs, a cadence and a `close`; the
  engine starts each after what it needs (`engine_work.start_order`, the list's order breaking
  only ties) and closes each before, so a new client is a `Concern` in `_services` with its
  `needs`, never a line in `create_app`'s lifespan, which only starts and stops `EngineWork`. Every
  piece of the work needs `one_off_tasks`, which needs the services the one-off tasks use, so the
  work stops before any service. The cadences: `EveryPass` (a step of the pass loop, given the pass's moment, in the
  list's order), `Every` (a loop of its own every so many seconds, its run guarded and logged
  with its `failed` line), `Loop` (a long-lived coroutine of its own) and `PASSES` (where the pass
  loop, `task_recovery`, starts; it runs every `engine_work.PASS_EVERY`, half a second). The
  engine's job rows stay `engine_jobs`' kinds; the list only says when its worker looks. The
  memory upkeep and the skill review are jobs too, each on a worker of its own one kind
  (`upkeep_jobs.py`: `memory.upkeep` hourly, `skill.review` weekly), each looked for every pass by
  an `Every` concern of its own name.
  `EngineWork` runs every start, then every loop under `BackgroundLoops`; a pass step or a close
  that raises is logged and the rest go on. Stopping ends the pass loop first, then closes every
  concern in reverse order; `own_work.RESTART_YIELD` is the concern whose close is the restart
  yield, which the loops that stop with task recovery and `ready_work` need, so they close before
  it and `stop(through=RESTART_YIELD)` is `app.state.yield_runs`. A new piece of the engine's own work
  is one `Concern` in `own_work`'s list, in the place it should start and run; an optional one
  (only `atlas serve` runs it) is also a name in `own_work.OwnWork`, which tests ask for with
  `create_app(own_work=)`. A tick is tested by calling it with a moment, no engine boot
  (`tests/api/test_engine_ticks.py`); a job's worker by its `look` on a clock the test moves
  (`tests/api/test_upkeep_jobs.py`).

- Background loops (`background_loops.py`,
  `docs/adr/2026-10-26-background-work-keeps-going-or-says-it-stopped.md`): every long-lived loop
  the engine starts (`task_recovery` and the loops beside it: `cloud_upkeep`, `atlas_mailboxes`,
  `campaign_exclusions`, `rolodex_envelopes`; `source_observers` and the loops beside it:
  `source_production`, `source_admission`, `stuck_connections`, `first_discovery`;
  `engine_jobs`, `financial_research`, `teaching`, `linear_events`, `routine_rewrites`, `briefs`;
  and
  `rolodex_changes` while a client follows the Rolodex) runs under `BackgroundLoops.start`: one
  that raises, returns, or ends with a CancelledError though nobody cancelled it is logged and
  started again after `FIRST_RESTART_WAIT`, doubling while it keeps failing up to
  `LONGEST_RESTART_WAIT`. A loop calls `background_loops.passed()` after each pass; one with no
  pass for `STALLS_AFTER` reads stalled (the engine's jobs pass as each run ends, and read stalled
  five minutes past their longest run, when the worker cuts it off). A loop that only starts and
  waits on loops of its own (`source_observers`) never reads stalled; each of those does.
  `/health` lists each loop (`loops`: name, state, restarts, and how it last stopped, `failure`:
  `how` raised, returned or cancelled, with the `error`'s type when it raised) and `ok` is false
  while one is restarting or stalled, still with 200: the desktop reads any other status as
  signed out. A new long-lived loop starts through `BackgroundLoops.start` (a one-off task through
  `OneOffTasks.spawn`), never a bare `create_task`, and guards what one pass does so a bad item doesn't restart it. Forget everything
  stops every loop but the outbound watchdog while it runs (`BackgroundLoops.paused`; that one
  reads none of the user's data and tells systemd the engine is alive, so pausing it would have
  systemd restart the engine midway, `start(pauses=False)`): each run going is cancelled where it
  waits and none starts again until it ends, then each starts as after a restart, so a loop that
  read the user's data before the delete keeps none of it after
  (`docs/adr/2026-11-09-forget-everything-holds-new-work.md`); a loop must survive being cancelled
  at any wait, as the engine stops it that way. Work a pass hands to a task of its own is marked
  `background_loops.part_of_pass` (task recovery's preparing of a Wake-up's source) and stops with
  it, given back ready; a loop still running `STOPS_WITHIN` seconds after it was cancelled turns
  Forget everything away (`NotStopped`) before it deletes anything. `test_forget_everything_stops_every_loop.py` fails
  on an engine coroutine still running partway through Forget everything, a recording's
  transcript in flight among them.

- One-off tasks (`atlas/one_off_tasks.py`,
  `docs/adr/2026-11-09-engine-services-declare-what-they-need.md`): work started beside a request
  or a pass that nobody awaits (a title, an app's setup, a transcript, an overview, the write-ups
  read, the Mac asked about documents, a file's pages drawn, a card's action, a reply or answer
  waiting for a run) goes through `OneOffTasks.spawn(kind, work, again=)`, the engine's one
  owner (`BackgroundLoops.one_offs`, handed to the desk, the recordings, the instant sources, the
  write-ups and the `Agent`; reached as `connection.loops.one_offs` in a handler). Forget
  everything's pause cancels each kind but those in `GOES_ON_THROUGH_FORGET` (a card's action, a
  reply or answer waiting for a run, a file's pages drawn), one started meanwhile before it
  begins, and calls each one's `again` once it has finished. It waits for a card's action
  writing the user's data through the tools (`OneOffTasks.writing`: a held Rolodex write) to end
  before it deletes anything, never for the rest of its task. A write that would begin meanwhile
  writes nothing then and begins once Forget everything has finished or was refused
  (`OneOffTasks.forget_finished`), so the user's approval isn't lost; a card that went with its
  chat or a Wake-up's is not carried out (`approval_cards.CardForgotten`). A CRM change keeps its
  page in step outside `writing`: that rewrite refuses a page that is gone. The engine's stop (`own_work`'s `one_off_tasks`) cancels them all.
  `scripts/check_background_tasks.py` (in `scripts/check python-static`) fails a `create_task`,
  `ensure_future`, `run_coroutine_threadsafe` or `TaskGroup` in `atlas/` outside the two owners,
  or an import renaming one, unless its `EXCEPTIONS` lists the function with how many tasks it
  starts and why (a race its caller awaits, a socket's pump, the gateway's own process).
  Desktop sockets carry `atlas-client.<version>` beside their bearer subprotocol.

- `atlas serve` listens on its profile's Unix socket on the server (`--uds`), or loopback in
  development. The gateway is the public door; `auth.py` re-checks the token on ordinary HTTP
  requests and WebSockets against the hash `atlas token set` stored, and refuses those requests
  when none is stored. The desktop's Sign out on an engine no gateway fronts posts
  `/account/sign-out`, which deletes that hash, so the old token stops working until `atlas
  setup` makes a new one, and closes every socket the token opened (`auth.OpenSockets`, close
  code 1008), sending them nothing more and reading none of what they send after; dialling again
  is refused. A profile the gateway
  serves answers it `signed_out: 0`. Tests build clients with `tests/api/rep_client.py`, which stores and sends a token;
  the `client` and `rpc` fixtures (`tests/api/conftest.py`) use it, and `tests/api/test_auth.py`
  proves ordinary routes and sockets refuse without it. OAuth returns and registered Linear
  event POSTs have independent verification. A sign-in's return,
  `GET /oauth/callback`: the user's browser carries no token, so the state it brings back
  (`atlas.sign_in_return`), which this process handed out once, is checked instead
  (`docs/adr/2026-10-09-the-gateway-forwards-sign-in-returns.md`). `atlas serve` runs without
  an access log, since that query carries a one-time code.
