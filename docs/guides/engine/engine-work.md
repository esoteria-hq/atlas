# Engine work

The engine's services and its own work: concerns and what each needs, one-off tasks, what start settles of the last process, and jobs (the worker, leases, the engine's own job kinds, Trace copies and run alarms). Moved from `atlas/AGENTS.md`. A code path in it that doesn't start at the repo root (`store/vault.py`, `api/rounds.py`) is under `atlas/`.

- The engine's services (the database, every client that needs closing, the agent, the sessions,
  the one-off tasks) and its own work are one declared list, `api.own_work.concerns`, each concern
  naming what it `needs`; the engine starts each after what it needs and closes each before, so a
  new service is a `Concern` with its `needs`, never a close in `create_app`'s lifespan. A task
  nobody awaits starts through its owner: a long-lived loop through `BackgroundLoops.start`, a
  one-off task through `OneOffTasks.spawn(kind, work)` (`atlas/one_off_tasks.py`), which Forget
  everything's pause and the engine's stop both reach; `scripts/check_background_tasks.py` fails
  a `create_task`, `ensure_future`, `run_coroutine_threadsafe` or `TaskGroup` anywhere else in
  `atlas/` unless its `EXCEPTIONS` say why
  (`docs/adr/2026-11-09-engine-services-declare-what-they-need.md`).

- What the last process left going is settled as the engine starts, before any work
  (`api.app._profile_database`): the cards and orders it was still asking
  (`approvals.settle_interrupted`) and, when it was killed, its runs (ended `cancelled`,
  `run_record.settle_interrupted`), their model calls (`cut`, `traces.settle_interrupted`) and
  its holds on spending (uncertain, still counted, `allowances.settle_interrupted`; a cloud
  computer hold no time window owns is released, `computer_costs.settle_interrupted`).

- Jobs: `atlas worker` is `atlas.proactive.worker.Worker(database, providers, clock, kinds=,
  openai=)` (`kinds` default `builtin_jobs(openai)`, empty since the Rolodex's reading became a
  run the engine starts, `api.rolodex_reading`; a job row of a kind no longer there is never
  claimed);
  each look (every `LOOK_EVERY`, 5 s; one that finds the database held past its wait by another
  process ends, and the next tries again) claims due jobs one at a time on a lease
  (`atlas.store.jobs.claim_due_job`), renewed every third of it while the run goes on
  (`renew_lease`; only a worker that crashed lets it run out; one stopping lets go at once,
  `let_go`), up to the longest a run of its kind may take (`JobKind(longest_run=)`, which every
  kind states and explains), when the run is stopped and recorded cut off; a run whose job is no
  longer its own (another worker took it) is stopped too, and every record of a run's end checks
  the run is still the job's, so a late run never frees another's lease. Its next run is moved on
  before it runs, and the run recorded in
  `job_runs`; a job failing a day in a row makes one stuck card (`store/stuck_cards.py`), off
  again once it runs well. A new job is a kind in `atlas/proactive/builtin_jobs.py` (`JobKind(run, longest_run,
  lease=, every=)`; `run` takes a `Using` and returns its counts (while it runs, `store.runs.job` names
  its job run, so a model call it makes outside any agent run is traced under it:
  `traces.job_calls`, `atlas trace show job:<id>`); the engine, not `atlas worker`, copies the
  Traces waiting in `trace_outbox` to the user's Langfuse every `trace_copy.EVERY` seconds
  (`own_work`'s `trace_copy`, `proactive/trace_copy.py`, their spans in
  `proactive/trace_spans.py`, the client `integrations/langfuse.py`): no job, so no job run
  every few seconds; a run's Trace is queued as it ends, a job run's once it called the model,
  and each copy first queues the side calls settled and never copied
  (`trace_outbox.queue_side_calls`: a coding job's per coding job, every other one alone);
  after each look `atlas worker` sends the server's run alarms their counts (`proactive/run_metrics.py`, StatsD
  to the CloudWatch agent: runs ended, failing, spend, failing in a row, the oldest waiting copy's
  age and how many Langfuse refused); `every`, when given, says how often it
  runs, asked at every look and kept by `atlas.store.jobs.set_every`, which moves its next run by
  as much) plus a migration
  adding its row (a built-in's id is its kind). `atlas.store.jobs.set_due_now(database, job_id, now=)` makes it run on the next look,
  or right after the run going. The worker's clock
  is `clock()` plus `sleep_until(moment)` (`SystemClock`); tests pass
  `tests/fakes/clock.MovableClock`, whose sleeps end only when the test moves it past them, so
  nothing really waits. The engine runs its own jobs the same way
  (`atlas.api.engine_jobs.EngineJobs`: a `Worker` over its own kinds, given the cloud computer,
  looking every `create_app(look_every=)` seconds, 5 by default, one lease of five minutes for
  all its kinds, so a briefly blocked event loop never loses one, and each kind's longest run
  named in `engine_jobs.py` (a purchases run's: 30 minutes); its waits look at the clock every
  second (`api.engine_clock`); under the engine's loop supervision, `api.background_loops`, a run
  ending counts as a pass), which `atlas worker` leaves alone:
  `link.purchases` (`docs/adr/2026-10-12-the-engine-runs-the-link-purchases-job.md`), resting
  (next run 9999-12-31, `store.purchases.RESTING`) until `RequestCardPurchase` makes it due, woken at start
  while a Link purchase waits; it follows Link purchases only (a Ramp purchase is paid by its
  Approve). `calendar.offers` (`atlas.api.offer_replies`) is the engine's too, every 15 minutes
  while an offer of times is open and resting otherwise: it proposes the booking card when the
  replies since the offer (all read again whenever one is new) show every guest, or the guest
  named to decide for the group, picking one time, which the engine publishes at once; some
  guests agreeing keeps it waiting quietly; a reading that settles nothing (a hedge, other
  times, a split, no answer about the times) and following that can't go on (a time past, a
  thread unread for a day, 14 days unpicked) make the offer's stuck card. A kind that follows one thing each is a `proactive.jobs.RowJobKind`: a job row of its
  own for each thing, added as the thing begins (`store.jobs.add_job`), its run handed its job's
  id and saying itself when it runs next (`store.jobs.run_at`, `RESTING`). The engine's
  `atlas_mailboxes.renewal:<order>` is one, a row for each placed Atlas mailbox order (Atlas
  balance, `docs/guides/engine/atlas-balance.md`). The hourly memory upkeep (`memory.upkeep`), the weekly skill review
  (`skill.review`) and the weekly Lessons review (`lessons.review`, `atlas.api.lessons_review`) are
  built-in jobs of the engine too, each on a `Worker` of its own one kind
  (`atlas.api.upkeep_jobs`), so an hour's model call never holds back a purchase on
  `EngineJobs`' worker; `own_work` looks for each every pass (`engine_work.PASS_EVERY`), one
  lease of five minutes and a longest run of 15 each (`.scratch/upkeep-job-rows/spec.md`).
