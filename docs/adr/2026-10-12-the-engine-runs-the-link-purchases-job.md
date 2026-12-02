# The engine runs the Link purchases job

Following the rep's Link purchases is a job like the Rolodex's reading: a row in the profile's
`jobs` table (`link.purchases`, added by a migration, so every profile gets it), claimed on a lease
and recorded in `job_runs` by the same `Worker`. Unlike every job before it, it runs inside the
engine (`atlas serve`), not `atlas worker`, which leaves a kind it doesn't run alone.

Paying is the reason. Once the rep taps Allow in Link, the job fetches the one-time card and has
the rep's cloud computer type it into the checkout. Only the engine reaches the cloud computer: the
worker's sandbox denies the private addresses cloud computers live on, and the machine broker's
socket that wakes a sleeping one isn't in it. The purchase card's status also has to follow Link on
the rep's screen at once, and the engine is what publishes approval updates. And the worker runs
its jobs one at a time, so a purchase allowed in the middle of a long Rolodex read would wait for
it.

The job runs every look (5 seconds) while a purchase waits or is being paid, and otherwise rests
(its next run far ahead) until a new purchase makes it due, so an idle profile records no runs.

## Considered options

- **In `atlas worker`.** Keeps "jobs run in the worker" whole, but needs the worker's sandbox
  opened to the cloud computer and the broker, a way for the engine to notice card changes the
  worker made, and a Link answer would queue behind the Rolodex's reading.
- **A loop in the engine with no row.** Simpler, but the job's runs and failures would be recorded
  nowhere, and it would be the one piece of scheduled work a migration can't add or change.

## Consequences

- `atlas.api.engine_jobs` runs a `Worker` over the engine's own kinds, with the cloud computer;
  `atlas worker` keeps the built-in ones (`builtin_jobs`). A new engine job joins the first.
- A purchase left being paid when the engine stopped is settled unknown at the next start
  (`settle_interrupted`): never paid twice. While the engine runs, a purchase being paid keeps
  its job for as long as a purchases run may take (thirty minutes); a run still going then is cut
  off, and the job's next run ends the purchase unknown
  (`2026-10-26-background-work-keeps-going-or-says-it-stopped.md`).
- A purchase paid with the Ramp Agent Card isn't followed by the job: Ramp asks nobody, so its
  card's Approve pays it, through the approval desk, which also runs in the engine. The job
  follows Link's purchases alone (`store.purchases`, by the payload's `provider`).

Amended by `2026-10-29-auto-review-checks-actions-under-a-code-floor.md`: the Ramp card's Approve pays only with the user's passkey (`atlas/approvals/spend_approval.py`).
