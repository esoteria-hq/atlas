---
name: formal-continual-harness
description: "Check a change to continual harness two-phase CAS refinements, snapshot rollback, closed-loop evaluation, or Forget everything against the TLA+ model in formal/continual_harness. Use when `scripts/formal.py covers` names it, or when asked whether a stale refinement can overwrite newer state, rollback can drift from pre-edit snapshots, unsafe or credential-bearing rules can be stored, or Forget everything can leak learned harness state."
disable-model-invocation: true
---

# The continual harness model

`formal/continual_harness/ContinualHarness.tla` models Atlas's continual-harness learning loop
across its two stores: `memories/HARNESS_STATE.json` (`atlas/memory/continual_harness.py`,
versioned `candidate`, `global`, and `archived` entries) and SQLite `refinement_ledger`
(`atlas/memory/continual_harness.py`, `atlas/harness/refinement_evaluator.py`, and
`atlas/store/self_improvement_forget.py`). TLC checks every interleaving of two refinement slots
planning and committing against one shared key, unsafe or credential-bearing proposals,
closed-loop promotion, TTL pruning, auto-rollback, manual rollback, and Forget everything with
`forget_hold` (4,101 distinct states, under one second).

The properties, in the user's words:

- **CASPreventsLostUpdate**: a refinement planned against an older entry version never commits
  over a newer version or concurrent create/delete.
- **RollbackRestoresPreSnapshot**: rolling back a pending or confirmed refinement restores the
  exact prior entry presence, scope, and content captured before that refinement ran.
- **ForgetClearsAllLearnedState**: once Forget everything purges under `forget_hold`, zero
  learned entries remain in `HARNESS_STATE.json`, zero rows remain in `refinement_ledger`, and no
  in-flight refinement from before Forget can write learned state afterward.
- **UnsafeOrCredentialItemNeverStored**: no entry failing threat scanning, instruction-security
  checks, credential detection, Vault policy, or forgotten-topic checks ever enters
  `HARNESS_STATE.json`.
- **PendingRefinementEventuallySettles** (liveness under evaluator and Forget fairness): every
  `pending_eval` refinement eventually settles as `confirmed`, `rejected`, `rolled_back`,
  `pruned`, or is cleared by Forget everything.

## Does the change touch it

`formal/continual_harness/covers.json` lists the covered functions in
`atlas/memory/continual_harness.py`, `atlas/harness/refinement_evaluator.py`, and
`atlas/store/self_improvement_forget.py` (last confirmed at commit
`de5198eee50026605410a2bf5bf4ad0faf1ec21f`). `scripts/formal.py covers` (in `python-static` and
the pre-push check) fails when any covered function changes since `covers.json`'s `sync` commit.
A change elsewhere that reads or writes `HARNESS_STATE.json`, mutates `refinement_ledger`, calls
`commit_refinement` or `rollback_refinement`, or alters `forget_hold` ordering in
`atlas/api/forgetting.py` or `atlas/harness/fast_refiner.py` touches this model too: read the
action table below and decide.

## Run it

```
uv run python scripts/formal.py check continual_harness
```

It installs the pinned Java and TLC the first time, verifies the model, then applies each fault
in `formal/continual_harness/breaks.json` and requires TLC to catch the named property on every
one. Also run the stateful property test against the real SQLite database and on-disk
`HARNESS_STATE.json`:

```
uv run pytest -q tests/memory/test_continual_harness_state_machine.py
```

## Read a violation

TLC prints the shortest trace to the failing state. Retell each step in plain words: the action
name mapped to its code below, and what changed in `HARNESS_STATE.json`, `refinement_ledger`,
in-flight plans, and `forget_hold`. To render a counterexample or the full flow as a Mermaid
statechart, read [`.claude/skills/statechart/SKILL.md`](../statechart/SKILL.md) and follow it
(the flow chart in `formal/continual_harness/flow/` was produced that way).

| Action | Code |
|---|---|
| `PlanRefinement` | `fast_refiner._precheck_skip` (`forget_hold.free()`) and `fast_refiner._prepare_batch` (loads `HARNESS_STATE.json` and snapshots `baseline_versions = state.versions()` before `await transport.reply`) |
| `AbortOnForgetHold` | `fast_refiner.run_fast_refinement` post-await guard (`if not forget_hold.free(): return _skip("forget_hold")`) |
| `CommitRefinement` | `continual_harness.commit_refinement` under `file_lock`: `_precondition_error` (CAS), `_policy_error` (threats, instruction security, credentials, Vault, forgotten), `_apply_write_edit` / `_apply_transition_edit`, `_ledger_status_and_scope`, and `_persist_ledger` |
| `EvaluatePromote` | `refinement_evaluator.evaluate_pending` (`forget_hold.free()`) -> `_evaluate_one` -> `_apply_sampled_verdict` -> `_promote_refinement` (`commit_refinement` with `promote` + `mark_evaluated(..., status="confirmed")`) |
| `EvaluatePrune` | `refinement_evaluator._evaluate_one` -> `_prune_refinement` (`commit_refinement` with `archive` + `_mark_pruned`) |
| `EvaluateCleared` | `refinement_evaluator._evaluate_one` when `_live_entries` is empty (`mark_evaluated(..., status="confirmed")`) |
| `EvaluateRollback` | `refinement_evaluator._apply_sampled_verdict` -> `continual_harness.rollback_refinement` on metric regression or high failure rate (`_restore_entry` + `_persist_ledger`) |
| `ManualRollback` | `continual_harness.rollback_refinement` on a confirmed refinement (`_restore_entry` + `_persist_ledger`) |
| `ForgetStart` | `atlas/api/forgetting.py` acquiring `forget_hold.holding()` |
| `ForgetPurgeFiles` | `atlas/api/forgetting.py` after `engine.loops.paused()` drains in-flight tasks: `memory_forget.forget_all()` -> `continual_harness.forget_all()` unlinking `HARNESS_STATE.json` |
| `ForgetPurgeLedger` | `atlas/store/forget_everything.py` -> `self_improvement_forget.forget_all(database)` deleting `refinement_ledger` and `harness_entry_outcomes` under the active hold |
| `ForgetFinish` | `atlas/api/forgetting.py` exiting `forget_hold.holding()` |

Replay every step of a violation against the Python code. If a step cannot occur in the code, the
model drifted: fix the model and state what was wrong. If every step can occur in the code, it is
a real bug: reproduce it in `tests/memory/test_continual_harness_state_machine.py` or
`tests/memory/test_continual_harness.py`, fix the product code, and keep the property intact.

## Update it

When covered code changes:

1. Compare the diff against the action table above. Pure formatting, comments, or logging changes
   need no model edit: skip to step 4.
2. Update `ContinualHarness.tla` so each atomic action again matches the code between `await`
   points and `file_lock` / SQLite transaction boundaries.
3. Change a property only when the product promise intentionally changed, and add a fault in
   `breaks.json` for any new safety or liveness check.
4. Run `uv run python scripts/formal.py check continual_harness`, commit the code change, then run
   `uv run python scripts/formal.py covers --update` and commit only
   `formal/continual_harness/covers.json` once you confirm the model describes HEAD. Update the
   sync commit noted above to match `covers.json`.

For drift across many commits, read
[`.claude/skills/maintain-formal-verification-skill/SKILL.md`](../maintain-formal-verification-skill/SKILL.md)
and follow it.

## What it leaves out

- Bounds: the checked config models one shared key, two concurrent refinement slots, entry
  versions up to 6, and one Forget-everything cycle (`MaxForgets = 1`). Multiple independent keys
  do not share CAS versions, so single-key interleavings capture the per-key races.
- Multi-edit batches within one `commit_refinement` call, reverse-order multi-edit rollback, and
  Phase-1 file recovery when SQLite fails inside `_persist_ledger`: these are exercised directly
  against real SQLite and disk files by `tests/memory/test_continual_harness_state_machine.py`
  and `tests/memory/test_continual_harness.py`.
- Delete-then-recreate ABA version reset: `continual_harness.py` removes a deleted entry from
  `HARNESS_STATE.json` and restarts a fresh `create` at `version = 1`, so `baseline_versions`
  protects against stale versions and concurrent create/delete, not an intervening delete
  followed by a fresh create of the same key before a stale update commits.
- Field length limits (`MAX_TITLE_CHARS`, `MAX_CONTENT_CHARS`, `MAX_TARGET_CHARS`), active entry
  cap (`MAX_ACTIVE_PER_KIND`), IDF-weighted digest rendering (`render_digest`), and targeted
  `forget_holding` predicates (tested in Python unit and state-machine tests).
