# A run waits for our own CI machine

Status: accepted (2026-11-28), replaced on 2026-12-07 by
`2026-12-07-ci-runs-on-githubs-machines-unless-ours-has-room-for-the-whole-run.md`. It replaced
"a run must not wait for it" in
`2026-11-27-the-engine-test-shards-run-on-our-own-machine-when-it-has-room.md`; the rest of that
record stands (the slots, the budgets, the kept times, the token, the runners' safety).

The machine was given only the shards it had room for when a run chose, and the rest ran on
Blacksmith, so that no run waited. It has eight slots and a full run has eight shards, so every
run that started while another was going paid Blacksmith for its engine tests. On 27 Nov a full
merge-queue run cost about 233 Blacksmith vCPU-minutes with every shard there (run 45962923486)
and about 50 with the shards on our machine (run 46119313668). The machine is rented by the
month whether it runs one shard or eight. A run waits for it,
however long its line: the saved minutes matter more than a pull request turning green a few
minutes later. A shard there takes about three minutes, so each run ahead is about three minutes.

## Decision

- **Up means every shard.** While one of the machine's runners is online, `scripts/own_runners.py`
  gives it every engine test shard of the run. GitHub holds the shards the slots can't take yet
  and hands them out as slots free up. A job's budget counts none of that wait
  (`scripts/ci_budgets.py`).
- **Down means Blacksmith.** The machine is down when none of its runners is online, or when a
  job has waited over 30 s for it while nothing runs on it: its runners can still show online a
  while after it went down. A line behind busy runners is the machine working, whatever its
  length. Any error, a missing token or no answer within 6 s still writes no route, and `pick`'s
  plan stands.
- **No counting, so no race.** The run no longer counts free runners, so two runs choosing at
  once can't count the same ones. The rule that a run gave the machine nothing while an earlier
  run had no shards yet is gone with the count.
- **Half a machine is still the machine.** With some slots offline every shard still goes to it,
  and the line is longer.

## Consequences

- A burst of pushes turns green later: the tenth run in line waits about half an hour for its
  engine tests. `gh variable delete OWN_RUNNERS` puts every later run back on Blacksmith.
- A shard already waiting when the machine goes down keeps waiting for it; the run is cancelled
  and all its jobs re-run, as before (`infra/ci-runner/README.md`).
- The merge queue waits in the same line as pull requests, in the order GitHub hands out the
  slots.

## Considered Options

- **Wait up to ten minutes, then Blacksmith.** Rejected for no limit. It would
  also bring back the count of the line and its race.
- **The Engineer pushes one change at a time.** A rule for one agent to remember, which leaves
  every other session's runs paying Blacksmith.
- **A second machine.** More rent to save minutes that waiting saves for nothing.
