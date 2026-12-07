# CI runs on GitHub's machines unless ours has room for the whole run

Status: accepted (2026-12-07). Replaces `2026-11-28-a-run-waits-for-our-own-ci-machine.md` and
the eight shards in `2026-11-22-ci-deals-its-shards-by-the-last-merges-file-times.md`.

A run waited for our own CI machine because Blacksmith charged by the minute and the machine was
already paid for. Atlas is now public, so GitHub's machines cost nothing and start a job in about
2 s. On 7 Dec we measured about 150 ci.yml runs. An engine shard took about 170 s on our machine
and about 560 s on GitHub's 4-core machines. Whole runs were still slower on ours: medians of
13.4 min for a pull request and 14.7 for a merge candidate, against 10.4 and 11.1 on GitHub's.
The machine has 8 slots, and one run sends it about 17 jobs (8 shards and 9 other checks), so its
shards waited a median of 6.5 min for a slot, and up to 24.

## Decision

- **32 engine test shards.** `scripts/selected_tests.py` deals the whole suite into 32 by each
  file's time. A pull request's selection takes as many as fit half a full shard's time each.
- **Our machine takes a run only when its free slots hold every job the run sends it.** Free means
  online, not busy and not held by a waiting job. A run sends its shards and up to 9 other Linux
  checks (`scripts/own_runners.py`; each workflow names its other jobs as `OTHER_JOBS`: ci.yml 9,
  the cloud computer's 3, the evidence check's 1). Otherwise the run uses GitHub's machines. No
  job waits behind another run's.
- **The document tools install beside the setup.** A shard starts LibreOffice, Poppler and ffmpeg
  installing right after it restores their package cache, then waits for the install just before
  its tests. They install without recommended packages, the man page index, fsync after each file
  or needrestart's scan.

## Measured

Pull request #238 ran the same commit twice: 5.2 and 4.5 minutes. With 24 shards a run took
6.0 minutes. With 32, a shard took 145 to 234 s, about 140 s of it tests and 45 to 60 s setup.

## Consequences

- With 8 slots the machine never holds a whole run. It earns its place again only with more
  slots, or for work that fits in what it has.
- At 32 shards the heaviest test files set the floor: one process ran 25 tests in 154 s while
  the shard's others took 111 to 128 s. More shards help only once those files are split by test.
- A run uses about 32 GitHub machines at once. The organisation's plan allows hundreds of jobs
  at once, which is plenty for several runs side by side.
