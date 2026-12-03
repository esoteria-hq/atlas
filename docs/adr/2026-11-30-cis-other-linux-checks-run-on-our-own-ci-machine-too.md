# CI's other Linux checks run on our own CI machine too

Status: accepted (2026-11-30). Extends `2026-11-28-a-run-waits-for-our-own-ci-machine.md`: what it
says of the engine test shards now holds for five more of ci.yml's jobs.

With the engine shards on our machine, Blacksmith still billed about 8,200 vCPU-minutes from
28 to 30 Nov (each job rounded up to a minute). Four ci.yml jobs could run there and were 60% of
it: the desktop's six jobs (static, builds and four test shards, 33%), each about 30 s on
8 vCPUs and billed a full minute; Python static (13%), under a minute on 16 vCPUs; real-app
(8%); and formal (7%). The machine is rented by the month whatever it runs. All four should
move, and the machine should take as much of the bill as it can (Linear ESO-615).

## Decision

- **One choice for the run.** `scripts/own_runners.py` already chose whether the machine takes a
  run's engine shards. It now also writes `machine=atlas-ci` for that run, and `changes` passes
  it on as its `machine` output. The routing step runs whenever `OWN_RUNNERS` is `on`, so a run
  with no engine tests still uses the machine. Down, switched off, or on any error, the output is
  empty and each job runs on the Blacksmith runner it had before.
- **Five jobs read it.** Python static, the desktop's jobs, real-app, formal and the `check` gate
  run on `needs.changes.outputs.machine || <their Blacksmith runner>`. Python static now waits on
  `changes` (about 15 s) to learn where it runs. `check` falls to Blacksmith whenever `changes`
  failed, since then no machine is named.
- **On the machine they skip what needs root or Blacksmith's caches.** A slot has no sudo, and
  `actions/cache` there reaches GitHub's store, where main keeps nothing. Real-app's apt install
  and caches, formal's cache and the desktop packages' cache are skipped. The slot's own home
  keeps Electron, the formal tools, uv's and Bun's caches between jobs.
- **The machine holds real-app's packages.** `infra/ci-runner/setup.sh` installs the list the
  real-app job and the verify container read (`infra/verify-linux/apt-packages.txt`), and `zstd`
  for Lean. Python static gets Node from `setup-node`, which Blacksmith's image had built in.
- **A slow GitHub no longer sends a run to Blacksmith.** On 29 Nov one read timing out at 3 s
  sent all 8 shards of run 46247174739 there; with five more jobs following the choice, each such
  miss now costs about 280 vCPU-minutes. A read that times out, loses its connection or gets a
  5xx is asked again while the deadline, now 12 s, allows. The runners list alone says whether
  the machine is up: when only the line of other runs' jobs can't be read, the runners' answer
  stands. A 403 is never retried, and a runners list still unread at the deadline leaves the run
  on Blacksmith, as before.
- **Pyright uses the slot's cores.** Its bare `--threads` counts every core Node sees, all 96 of
  the machine's, and its workers were killed for memory in a slot of 12 cores and 15 GB, where it
  then waited on them for 16 minutes (PR #676's first run). `scripts/check` passes it the cores
  the process may run on. Python static also gets a 10-minute limit, so a stuck check can't hold
  a slot for the default six hours.

- **The other workflows choose the same way (Linear ESO-616).** The evidence workflow's three
  jobs and the cloud computer's service checks each run after a `where` job on a 2-vCPU
  Blacksmith runner, which runs `own_runners.py` with no shards and names the machine as
  `changes` does. They keep their names, since the merge waits on `evidence` and `linear-issue`,
  and they run even when `where` failed, on Blacksmith: a required check that is skipped counts
  as passed. `evidence` then fails, so a change lands only when every job of the evidence
  workflow passed, `where` too (ESO-850). Merging the three into one job was the other way to stop paying three minutes for
  seconds of work, and would have changed the names the merge waits on.

  **3 Dec 2026.** The required `evidence` check now uses the workflow's existing GitHub-hosted
  job. Recent runs spent more time waiting for a slot on our machine than checking the
  description. The job reports the same `evidence` status and still routes the upload mover.
  The mover keeps its own write permissions and runs only on open, ready pull requests.
- **The machine keeps Chrome stable current.** `setup.sh` installs it from Google's repository,
  as a cloud computer does, and a timer upgrades it every six hours; the service's tests take a
  worker per core of the slot, where `-n logical` would count all 96.
- **`changes` runs on 2 vCPUs.** Its selection takes seconds, and Blacksmith bills the minute.

## Measured on the first run (PR #676, run 46363777904)

Every routed job ran on an `esoteria-ci-<n>` runner. Formal took 178 s (about 135 s on
Blacksmith), the engine shards 158-174 s as before, the desktop's test shards 40-53 s (about 35 s
there): Bun and the shard times are fetched over the network each job, and its tests run slower
on the machine's 12 threads. Python static took 63 s once pyright had the slot's cores, pyright
38 s of it (25 s on Blacksmith's 16). The desktop's type and lint checks used 6.3 and 8.8 s of
CPU on those threads (2.6-4.3 s on Blacksmith), Python format and lint about twice their
Blacksmith CPU. Those budgets, the desktop jobs' setup and Python static's running now hold the
machine's numbers, and the old ceilings stay their targets. The run's 18 jobs
took about six minutes on the 8 slots, against about four on Blacksmith.

## Consequences

- A full run gives the machine 18 jobs where it gave 8, and a run's later jobs wait for slots:
  each run is a couple of minutes slower, and a burst of runs waits longer.
- `gh variable delete OWN_RUNNERS` still puts every job back on Blacksmith.
- The machine has to be set up again (`setup.sh`) when real-app's package list changes.
- Still on Blacksmith: `changes` and each workflow's `where`, which decide whether the machine is
  up. The server's conformance moved later the same day, into a throwaway virtual machine
  (`2026-11-30-the-servers-conformance-runs-in-a-throwaway-virtual-machine-on-our-ci-machine.md`).
- A machine that goes down while jobs wait for it leaves them waiting, up to GitHub's 24 hours,
  until someone cancels the run and re-runs all its jobs (`infra/ci-runner/README.md`).

## Considered Options

- **A budget of its own for each job on the machine**, as the engine shards have. Their names
  don't change, so they answer to the budgets they had, widened where the machine measured slower.
- **Move `changes` too.** It must run where the machine being down can't stop it.
