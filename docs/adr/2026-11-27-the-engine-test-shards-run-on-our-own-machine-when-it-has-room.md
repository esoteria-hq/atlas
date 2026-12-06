# The engine test shards run on our own machine when it has room

Status: accepted (2026-11-27), switched on that day. Its rule that a run must not wait for the
machine, and with it the count of the machine's room and the two-runs race, was replaced on
2026-11-28 by `2026-11-28-a-run-waits-for-our-own-ci-machine.md`.

The engine's test shards are most of what CI pays Blacksmith for. A full merge-queue run on
26 Nov took 4 min 3 s and used about 140 vCPUs at once; each engine shard was about 35 s of
setup and 123 to 153 s of tests on 8 vCPUs. We rent one machine for CI alone (Hetzner AX162-1:
EPYC 9454P, 48 cores, 96 threads, 128 GB, Linear ESO-552). On 25 Nov ci.yml ran about 230
times, 33 an hour at the busiest, so the machine will often be full. A shard it has no room for
must run on Blacksmith as before, and a run must not wait for it.

## Decision

- **The `changes` job chooses, last.** After `pick` plans the shards, `scripts/own_runners.py`
  reads our runners from GitHub (online, busy) and ci.yml's runs in progress with their jobs. The
  machine's room is its online runners less those busy or running a job, less the jobs already
  waiting for them. The first shards up to that room get the runners' label `atlas-ci`; the rest
  keep `blacksmith-8vcpu-ubuntu-2404`. It is the job's last step, so the shards it gives the
  machine exist within a second of the job's end (measured on 12 runs, 26 Nov), and the next
  run's choice counts them as waiting.
- **Two runs choosing at once.** A run gives the machine nothing while another run started
  choosing before it (by the step's start, then run id) and has no shards yet. Two choices
  within the time GitHub takes to show a step started can still both count the same runners.
  The next run counts the shards left waiting, so that never compounds, and those shards wait
  at most for the machine's first shard to end. How often it happens is measured once the
  machine runs.
- **Down means Blacksmith.** Offline runners count for nothing. A job waiting over 30 s for the
  machine means it is down or overrun though its runners still show online, and gives it
  nothing. Any error, a missing token or no answer within 6 s writes no route: `pick`'s plan
  stands. The repository variable `OWN_RUNNERS` set to `on` switches it on; unset, nothing
  changes (tests/scripts/test_ci_workflows.py holds that).
- **One slot per CCD.** The EPYC's 48 cores are 8 groups of 6 that share an L3 cache. Each
  group is a runner slot: a systemd service as a user of its own, held to its 12 threads by its
  cgroup (`AllowedCPUs`), with 15 GB, its own /tmp and home, and no view of other users'
  processes. A shard there starts 12 test processes (`scripts/shard_parts.py` counts the cores
  it may use). Twelve, not Blacksmith's eight: the EPYC's all-core boost is 3.65 GHz (AMD), and
  on 8 of its threads a shard would likely run longer than on Blacksmith. A hook before and after
  each job kills what the job left running and empties its /tmp; checkout cleans the tree. uv's,
  Bun's, hk's and the skill scans' caches stay in each slot's home: the caches main keeps are
  Blacksmith's, which the machine can't reach.

  **6 Dec 2026.** Four more slots, each on half the cores of two CCDs (slot 9 on half of slot 1's
  and half of slot 2's), twelve in all. With eight, every slot was busy 55% of the day and a job
  waited a median 87 s for one (p90 7 to 10 minutes), while the machine's cores were at most 60%
  busy over any ten minutes: much of a job is network and single processes. A shared slot also
  starts 12 test processes; the slots together are held to the machine's memory less 8 GB (their
  slice), so an overrun ends a job, not the machine's services.
- **Each hardware keeps its own budget.** A shard on the machine is named `(3/8 own)` and
  answers to `python-tests (own shard)` in `.github/ci-budgets.json`, set from its first week's
  p95. One budget would let a slower setup or test run on either hide under the other's.
- **The kept file times stay on Blacksmith's scale.** A shard on the machine keeps its times as
  `engine-test-times-own-<n>`. `scripts/durations_from_ci.py` scales its files by how much longer
  they took there than the times they were dealt by, so a file that ran on slower cores doesn't
  deal as heavier in the next run.

## The token and the runners' safety

- **The token.** Listing a repository's runners needs the repository permission
  Administration, read, which the run's own token can't get. A fine-grained token with only that,
  on this repository only, is the secret `OWN_RUNNERS_TOKEN`. The runs and jobs are read with the
  run's own token (`actions: read`). The runners are the repository's own, not the
  organization's, so no other repository can use them.
- **Who can run code there.** ci.yml runs on pull requests and the merge queue. The repository
  is private and allows no forks, so only people with write access can open a pull request or
  push a workflow, and they can run code there by either. The runner user has no password, no
  sudo and no login, holds no key to any other machine, and the firewall lets in only SSH. A job
  can read its own slot's runner credentials, so a job can affect that slot's later jobs; only
  people already trusted with the repository's secrets can run one.

## Considered Options

- **A choosing job of its own, run one at a time** (a concurrency group with `queue: max`).
  It would close the race for good, but it puts another job's wait for a runner, 5 to 10 s
  (measured), in every run's way.
- **The machine answers "claim n slots" itself.** No race either, but it opens a port on the
  machine and adds a service to keep.
- **Ephemeral runners, one per job.** A clean machine every job, but each re-registration needs
  a token with write access on the machine.
- **8 threads a slot, 11 or 12 slots.** More shards at once, each slower than Blacksmith's.
