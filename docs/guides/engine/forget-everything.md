# Forget everything

What Forget everything clears and keeps, each table's fate, and the hold that keeps new work from starting while it runs. Moved from `atlas/AGENTS.md`. A code path in it that doesn't start at the repo root (`store/vault.py`, `api/rounds.py`) is under `atlas/`.

- Forget everything (`rep.forget`, `docs/guides/api/contracts.md`; the store's part is `store.forget_everything`, <!-- allow-word: rep -->
  each table's fate `store/forget_everything_tables.py`) clears every store of what Atlas learned
  about the user and the people in their work: memory and its drift copies, LESSONS.md with its
  change log and copies (`memory.lessons.forget_all`), Your voice, the user's
  sessions, the Rolodex's readings' sessions, and Atlas's Wake-ups', Coordinator runs', rounds'
  and first discovery's sessions (a Wake-up's and first discovery's cards with them;
  `docs/adr/2026-10-31-forget-everything-takes-atlass-wake-ups.md`), the round notes, first
  discovery's quotes (`first_discovery.forget_words`: how far it got stays, so it doesn't run
  again), what each finished routine run read and saved (its messages and steps, and the changes
  that started it, `routines.forget_finished_runs`; its session, task and card stay), each card's
  worth research (`store.financial_forget`: its sessions, what it read and the passages its
  findings quoted, which read `FORGOTTEN_QUOTE`; figures, kinds, goals, reasoning and the ledger's
  money stay), the Coordinator's private decision reasons, the memory
  upkeep's progress, the user's words beside Atlas's work, Traces, who was passed over, Open
  items (each store's
  `forget_all`: items, history, checks, ties, coverage, reconciliations; the check routines
  deleted, they and their runs' tasks, cards and routine blocks keeping none of their items'
  words, what each run delivered kept as a routine run's is), their observations (but a meeting's, kept with its write-up, and one a first discovery
  batch names), routine memory and staged progress, page suggestions and the suggestions shown
  and picked, the day's starters, every Glance (the two hourly
  jobs' marks over them kept, as a `seq` is never used again), and the Rolodex (folder,
  index, forgotten marks and the "don't relearn" markers among them, envelopes, envelope reads, to
  read, threads read, readings, first fills seen, Rolodex notes, files handed in, old tables),
  Dictate takes, the secret requests, demonstrations' words and card dismissals a gone session or
  card left, the retired routine proposals, each handled Linear delivery's payload and what each
  messaging text said (Twilio, WhatsApp Business: its ids, addresses and status stay, so a replay
  is still refused), and each answered request's fingerprint (`answered_requests`: its key, method
  and outcome stay, so a request sent again under its key is told it was answered before Forget
  everything, `FORGOTTEN`, and never runs; the first answers the engine kept in memory go too, and
  a keyed request that comes meanwhile waits to be accepted until Forget everything ends,
  `RequestsGoing.forgetting`), and the crash reports and logs the user's desktops sent the server
  (`store.desktop_sends`: every file in `paths.desktop_crashes_dir()` and
  `paths.desktop_logs_dir()`, where an older Atlas kept the logs the user sent, since a log's window
  errors can quote what the user typed; a debug report keeps nothing on the engine); then
  every session left has its frozen prompt built again, so none holds a copy of the memory or the
  Rolodex's index (`frozen_prompt.rebuild_every`, one look over the skill folders for them all:
  `skills.catalog.one_look`). It keeps routines and their runs' cards, other cards but a Wake-up's
  or first discovery's, a routine run still at work, waiting on the user or yet to begin whole,
  each card's worth and the month's money, meetings and write-ups, the brief
  switches and who is Left out (pages of their handles alone, and the campaign-only
  `left_out_people`). Each step reads what is there, so pressing it again ends the same
  (`tests/store/test_forget_everything.py`, which fills every table and checks each against its
  fate; `tests/api/test_ws_forget_everything.py` is the wiring).
  No new work starts while Forget everything runs (`store.forget_hold`, a process-held file lock;
  `docs/adr/2026-11-09-forget-everything-holds-new-work.md`): every background loop of the
  engine is stopped where it waits until it ends (`api.background_loops.BackgroundLoops.paused`:
  the pass loop, the apps' admission and production, first discovery, the envelopes and every
  other but the outbound watchdog, which reads none of the user's data and tells systemd the
  engine is alive, so pausing it would have systemd restart the engine midway), and so is every one-off task that reads (a transcript, an overview, a title, the
  write-ups read: `atlas.one_off_tasks`, those that must happen started again after), so a loop
  or task that read the user's data before a delete keeps none of it after; task
  pickup leaves ready work waiting (`task_recovery._held`), a run the Agent would start at once
  is queued ready instead (`harness.run_admission`, its pictures kept for the run that takes it;
  a new chat message while it runs stops the chat's held messages, `run_admission.replaced`),
  no job is claimed (`Worker._claim`) and one claimed as it began is let go, due again, and
  Your voice's learning (`YourVoice._start`) doesn't start, so what comes meanwhile starts once
  it ends and none of it reads what is being forgotten after its store's step. Work asks with the lock shared
  (`free`), so askers never hold one another back; Forget everything takes it alone, waiting a
  quarter second for askers before it refuses as already running. The memory
  upkeep's run going is cut off in `job_runs` (`store.memory_upkeep.cut_off`,
  `store.jobs.cut_off_run`), so it keeps nothing when its model answers (`jobs.still_running`)
  and its worker stops it at the next renewal; letting go makes the job due again. Nothing of
  the hold is stored, so a crash leaves only the lock, which the OS lets go.

- The app's button (`rep.forget`) and `atlas forget-everything` run one function,
  `api.forgetting.forget` (the command its part after the hold, `forget_held`, since it takes
  the hold itself), against the engine parts it stops work through (`forgetting.Engine`):
  the live engine's socket connection, or parts `api.forget_command` builds while the profile's
  engine and worker are stopped (the profile's own providers and cloud computer with its machine
  broker, an Agent and live sessions with nothing running in them, background loops with none
  started). The command refuses, nothing changed, while anything else has the database open
  (`store.db.leave_wal`, which `atlas compact` asks too: SQLite leaves WAL only while no other
  connection, an idle one included, holds it, and a crashed process holds none). It takes the
  hold (`forget_hold`) before that check and keeps it to the end, so an engine or worker started
  after the check starts no new work through the doors that ask it, though its background loops
  would run, since only an engine's own Forget everything pauses them. With `--next-tester`,
  for a test profile reset for its next tester, Atlas's own past work and every brief and file it
  made go too, so Home, Needs you, What Atlas did and Documents show nothing of the old world:
  Forget everything runs `store.forget_for_next_tester`'s declarations after its own. Every session
  left goes in the sessions' phase as the user's Delete takes it (a job's, an event's, a routine
  run's, Atlas's own check's, a brief's, a page ask's; its cards, Findings, results and brief with
  its tasks), so the steps after it find what each left; then every routine run without a task
  and every expired run kept for What Atlas did (the routines stay and run at their next time;
  brief delivery admits a gone brief's occurrence again, which a run left behind would make fail
  on `UNIQUE(routine_id, occurrence)`), every morning slot (so today's, past its window, is never
  admitted as a missed, stuck brief; inside it, the brief is written afresh), every published
  file through `published_files.delete`, the Docs (the user's own too), Canvases and read stamps
  left naming none, and the drafts Atlas saved and invites it sent. What stays is the one list in
  `store.forget_for_next_tester`'s first lines. Running it again ends the same
  (`tests/api/test_forget_everything_command.py`). The command signs nobody out of Atlas or the
  user's apps. Both ways sign the plans' programs out of the accounts signed in for Atlas alone
  (`harness.plan_sign_outs`: `claude auth logout`, `codex logout`, each on its folder under
  `plans/`), delete `plans/`, and drop a plan chosen on an account for Atlas alone
  (`store.model_keys.forget_plan_for_atlas`), so the chats run on the user's own key or Atlas's
  AI, or with neither Settings asks which AI to use, rather than move to the account the user's
  terminal signs in to; a plan on the program's own sign-in or a pasted token stays, and so does
  one config.yaml names, still on Atlas's own folder, which then says to sign in again. A Claude
  folder kept because its sign-out failed is marked (`paths.plan_sign_out_due`), so nothing starts
  Claude Code there until it signs out or the user signs in again. The logins the user's terminal uses stay. A Claude Code sign-out that
  fails or can't start (Claude Code gone) keeps its folder, since on a Mac Claude Code keeps the
  login in a Keychain entry named for it; Codex keeps its whole login in its folder, so that goes
  even when `codex logout` fails. A folder that won't delete stays too. Either ends Forget
  everything not finished (`Forgetting.not_finished`, raised as `NotFinished` after the steps
  after it and the disk wipe have run, with the disk's words too when that also failed). The app
  gets `NOT_FINISHED` and shows its words as they are, saying which account may still be signed
  in and why; running it again under the same request key signs out and deletes what is left
  (docs/adr/2026-12-07-atlas-names-the-account-its-plan-runs-on.md).
