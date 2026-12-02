# Background work keeps going, or says it stopped

Status: accepted (2026-10-26).

The engine's own work runs in long-lived loops: task recovery (which starts ready work, resumes
approved cards and does Atlas's rounds), the cloud computer's upkeep, the engine's jobs, briefs,
Linear events, the apps that tell Atlas of changes, and others. Each was a bare
`asyncio.create_task`, so one exception that escaped a loop ended it for good, with nothing in the
log after its traceback and a `/health` that still said ok. A database held past its wait while
recovery read the ready work did exactly that: approvals never resumed and rounds stopped,
silently (PR #134 issue 03).

Now every such loop runs under one supervisor (`atlas/api/background_loops.py`). A loop that raises,
returns when it should go on, or ends with a CancelledError nobody asked for (a cancelled call deep
inside it) is logged and started again after a wait that doubles while it keeps failing (one
second, up to five minutes). Each loop says when it finishes a pass; one that hasn't for a long
while (fifteen minutes) reads stalled. A loop that starts loops of its own starts them under the
same supervisor, so each says when it passes: the apps' watch (`source_observers`) is four loops,
production, admission, stuck connections and the first look over a new mailbox, any of which can
hang or return on its own; following the Rolodex's changes is one too while a client follows.
`/health` lists every loop with its state, restarts and how it last stopped (raised, with the
error's type; returned; or cancelled), and `ok` is false while one is restarting or stalled. It
still answers 200: the desktop's sign-in check reads any other status as signed out or
unreachable, and the server's provisioning waits for 200 as "the profile answers". Recovery also
reads its ready work and fails work that couldn't start inside its guard, and a cloud upkeep pass
that breaks is followed by the next, so those failures no longer restart anything.

The jobs a `Worker` runs (the engine's `link.purchases`, `calendar.offers` and Atlas mailbox
renewals) were cut off at the end of a fixed lease, picked as the longest a run should take. A
checkout can outrun any such number (PR #134 issue 09): cut off mid-pay, the purchase ended
unknown though it may have been paid, or another worker could take the job and follow it again.
The lease and the longest a run may take are now two numbers:

- **The lease** says how long a job stays held once its worker stops renewing it. The worker
  renews it every third of it while the run goes on (`store.jobs.renew_lease`), so it runs out
  only when the worker crashed or its event loop was blocked for two thirds of it. The engine's
  jobs hold five minutes: a step that blocks the loop for a while never loses one, and a crashed
  engine's job is taken up five minutes after it restarts. A worker that stops (a deploy) cuts
  its run off and lets go of the job at once (`let_go`), its schedule untouched.
- **The longest run** each kind states (`JobKind(longest_run=)`), named and explained where the
  kind is built: how long a run of it may honestly take. A purchases run's is thirty minutes:
  each purchase waits for the cloud computer and then up to 90 seconds to pay, and Link's spend
  request lasts thirty minutes. Past it, renewal stops, the run is cancelled and recorded cut off,
  and the worker goes on to the next job: a hung run holds nothing forever, and `atlas worker`,
  which has no `/health` and runs one job at a time, never stops every job behind one. A purchase
  it was paying ends unknown at the next run, never paid twice. The engine's jobs say they passed
  as each run ends, and read stalled five minutes past the longest run.

A run whose job is no longer its own is stopped at once: the renewal finds another worker took the
job (its run was marked cut off when the other claimed it), or the lease ran out while renewals
failed. Every record of how a run ended checks the run is still the job's
(`job_runs.status = 'running'` for its run id), so a run that ends late never marks the job ok nor
frees the lease another worker holds.

## Considered options

- **A bigger fixed lease for purchases.** The issue's own suggestion. Any number is a guess that
  the next slow site beats, and a longer lease also delays taking the job up after a crash.
- **A lease renewed while the run goes on, without an end.** A run that hung held its job
  forever: the engine's jobs read stalled but were never restarted, and `atlas worker` stopped
  every job silently.
- **A lease renewed while the run goes on, up to the longest its kind may take (chosen).** The
  longest run is a judgement for each kind, but a generous one costs only how long a hung run
  waits before it is cut off, unlike the lease, whose length also delays taking a job up after a
  crash.
- **`/health` answering 503 when a loop is down.** Clearer for a plain HTTP check, but the desktop
  would show the user as signed out and a deploy's smoke check would roll back over a loop the
  supervisor is already restarting.

## Consequences

- An alarm on a dead or stalled loop has to read `/health`'s body (`ok`, `loops`), not its status.
  None does yet.
- A purchase is cut off only when the engine stops or its run passes thirty minutes, and is then
  settled unknown by the job's next run, never paid twice: this narrows
  `2026-10-12-the-engine-runs-the-link-purchases-job.md`.
- A new job kind must say how long a run of it may take; there is no default.

Amended by `2026-11-06-the-engines-own-work-is-one-list.md`: the loops are started and stopped from
one list of the engine's own work (`atlas/api/own_work.py`), still each under this supervisor.
