# How Atlas learns, evaluates, rolls back, and forgets a harness rule

Atlas proposes a candidate rule from draft revisions or attribution signals. The admission gate
blocks threats, instruction-security violations, credentials, Vault terms, forgotten topics, or
stale CAS baselines; clean rules are saved on trial (`candidate`) with a `pending_eval` ledger
row. Closed-loop evaluation promotes improved candidates to active (`global`), archives unused
candidates past TTL (`pruned`), or auto-rolls back regressions to their exact pre-edit snapshot.
Pressing Forget everything holds new work, drains in-flight proposals, deletes both
`HARNESS_STATE.json` and `refinement_ledger`, and returns to a clean slate.

`chart.mmd` and `report.md` come from the model in `formal/continual_harness/ContinualHarness.tla`
with `Flow.cfg` (one entry key, one refinement slot, unsafe proposals enabled, one Forget cycle;
73 states) and `view.ts`. To draw them again, from the repo root, into a new folder:

```
read -r JAVA TLA2TOOLS <<X
$(python3 -c 'import sys; sys.path.insert(0, "scripts"); import formal; print(*formal.install())')
X
export JAVA TLA2TOOLS
.claude/skills/statechart/scripts/statechart formal/continual_harness/ContinualHarness.tla --config formal/continual_harness/flow/Flow.cfg --view formal/continual_harness/flow/view.ts --out <new folder>
```

then copy `chart.mmd` and `report.md` from it into this folder.

What the chart hides: internal steps inside "Forgetting everything" that abort an in-flight
proposal on Forget hold (`AbortOnForgetHold`) and wipe `HARNESS_STATE.json` before clearing the
SQLite ledger (`ForgetPurgeFiles`), totaling 19 hidden steps. The flow leaves out a second
concurrent refinement slot racing on the same key (`CASPreventsLostUpdate` under concurrent
planning and `EvaluateCleared` after another refinement deletes a candidate), which the full
`formal/continual_harness/ContinualHarness.cfg` model checks.
