# CI deals its shards by the last merge's file times

Status: accepted (2026-11-22).

The engine's eight test shards and the desktop's four are dealt by each test file's time, slowest
first, each to the shard with the least so far. The times were two committed files,
`tests/durations.json` and `desktop/tests/bun-durations.json`, which someone refreshed by hand
from a green merge-queue run (`scripts/durations_from_ci.py`). Between refreshes they went stale.
On 22 Nov the trace files still read 128 s and 67 s after #502 made them 35 s and 16 s, and the
write-ups and coding job files had halved. Dealt by the committed times and costed by queue run
44966236388's own, the slowest engine shard took 143 s against the fastest's 105 s. Dealt by that
run's times, all eight came out at 104 s. The six queue runs before showed 14 to 46 s between the
slowest and the fastest shard.

## Decision

Every push to main keeps its queue run's times, and every run deals by the newest kept.

- **Kept on main.** `test-times.yml` runs on every push to main. Main takes the very commit its
  merge-queue run checked (`docs/adr/2026-11-22-main-takes-the-queues-commit-and-keeps-only-its-caches.md`).
  That run's shards recorded every file's time: the engine's shards as their `engine-test-times-*`
  artifacts, the desktop's as their JUnit. The workflow merges them with `scripts/durations_from_ci.py`
  and saves them as a cache on main, keyed by its run, so every PR and queue run can read it. The
  queue's own run can't save them: a cache it writes stays on its temporary branch.
- **Read once a run.** A run's `changes` job restores the newest such cache by its key's prefix.
  It hands the times to every test shard as the run's `shard-times` artifact. So one run's shards
  always deal by one set of times, whatever is saved meanwhile: a file can't fall between two
  shards' deals or into both, and the desktop's shards are still checked to have run every test
  file once.
- **Said out loud.** When no kept times can be reached, the shards deal by the committed files,
  and the run says so with a warning. That happens before the first merge after this change, and
  when a week passes without a merge, after which the cache expires.
- **The committed files stay** as that fallback, and a split still gives its new files their
  share of the old one's time.

## Considered Options

- **Refresh the committed files by hand, more often.** That is what went stale. It also makes
  every refresh a commit.
- **Commit the times from CI on every merge.** Main takes changes only through the queue, so it
  would be a PR a merge, each one a queue run.
- **Each shard restores the newest cache itself.** Two shards of one run could read two
  different saves and deal differently, which drops or doubles files.
