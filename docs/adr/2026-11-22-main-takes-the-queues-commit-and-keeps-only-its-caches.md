# Main takes the queue's commit, and keeps only its caches

Status: accepted (2026-11-22).

Since main takes changes only through the merge queue
(`docs/adr/2026-11-21-main-takes-changes-only-through-a-merge-queue.md`), each new commit on main
is the commit a queue run already checked whole. The ruleset merges with a merge commit, groups
ALLGREEN and builds up to five entries: entry k is tested as main plus the PRs before it plus its
own, and main fast-forwards to the last green entry's commit. From 21 Nov, every commit main moved
to had a passing `merge_group` run on that same commit; #484 and #487 merged as a group of two,
and main ended on the second entry's tested head. So `ci.yml` runs on pull requests and the queue
only: its run on main repeated the queue's, about 18 a day, 6,200 vCPU-minutes a day (the week to
21 Nov).

Main still needs a run of its own for its caches. A cache belongs to the branch that wrote it:
every PR and queue run reads main's, and a queue run's stays on its temporary branch, where no PR
reads it (Blacksmith follows GitHub's rule: PR run 44937047361 restored main's apt archives from
18:14, not those queue run 44935236348 saved at 18:26). Without main's runs, a cache whose key
changed (a new `bun.lock`, a changed skill) would miss in every PR and queue run until someone
noticed. `main-caches.yml` writes ci.yml's caches on main, with ci.yml's own steps, on a merge that
changes what a key hashes and daily (the apt archives' key is new each run, and a cache unused for
a week expires); a test holds its steps and paths to ci.yml's.

What read main's push runs reads the queue's: `scripts/durations_from_ci.py` takes any green run
and the queue's record file times like every full run; the factory's main watcher looks CI up by
commit, which finds the queue's run. `server.yml` still runs on main: the queue doesn't run it.

## Considered Options

- **Keep the full run on main** as a second sample: it found one flaky test the queue's run on the
  same commit passed (now in `docs/flaky-tests.md`), at the price of the whole suite again.
- **Seed caches from the queue's runs**: they can't be read by PRs, so it does nothing.
