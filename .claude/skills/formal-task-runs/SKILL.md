---
name: formal-task-runs
description: "Check a change to how a task and its runs move against the TLA+ model in formal/task_runs. Use when `scripts/formal.py covers` names tasks.py's claim, finish, fail, stop, continue_task or requeue, task_endings, run_record, runs.end, suspend_family, task_recovery's take-up, task_methods' Stop or Continue, action_reviews.settle or app._profile_database; when adding a writer of tasks.status or runs.ending; or when asked whether the user's Stop can come undone, a run can be left going after a restart, or a run can keep holding work that waits."
---

# The task and runs model

`formal/task_runs/TaskRuns.tla` describes one task and the runs that work it
(`docs/adr/2026-11-10-every-lifecycle-is-declared-once.md`): the `tasks` row (status,
stop_requested, wait_reason, owner, epoch, lease) and each run's `runs` row (its ending, NULL
while it goes). TLC checks every order of these steps, each the code between two awaits, for 3
runs, one engine restart, two presses (Stop or Continue), a stalled event loop and an allowance
running out:

- the run's begin, its card, and its end (`Agent._task_events`, `task_endings.finished` or
  `yielded`, then `run_record.ended` after the last event is handed on);
- the pass loop's take-up (`TaskRecovery.take_up_ready`, `tasks.claim`), with its
  `await reconcile` for a step a killed engine left;
- the user's Stop and Continue (`task_methods.stop`, `continue_task`), and a card they decide
  later (`action_reviews.settle`);
- an allowance running out (`task_suspension.suspend_family`), the lease running out, the engine
  killed, and the next one starting (`run_record.settle_interrupted`).

The properties, in the user's words:

- **StopStaysStopped**: the user's Stop holds until their own Continue or Try again. A run that
  ends late, start-up recovery, a card decided later, an allowance or a lease running out never
  brings the work back. The harm it prevents: work the user stopped goes on, or comes back as a
  failure Try again restarts.
- **NothingOwnsIdleWork**: once an engine is up, every run with no ending is its own (the last
  engine's ended `cancelled` at start), and work that is queued, waiting or ended has no owner.
  The harm it prevents: a run shows as working for good in Traces, or a run whose allowance ran
  out still holds the work it paused and its late end moves it.

## Does the change touch it

`covers.json` lists the code the model describes. `scripts/formal.py covers` (in `python-static`
and the pre-push check) fails when any of it changed since `covers.json`'s `sync` commit. It
covers all of `atlas/store/lifecycles.py`, since the model copies `TASKS.moves`: a change to
another lifecycle there needs only a read and `covers --update`. A new writer of `tasks.status`
or `runs.ending` anywhere touches it too: find which action below it is, and whether it awaits
between reading the row and writing it.

## Run it

```
uv run python scripts/formal.py check task_runs
```

About 192,000 distinct states; about ten seconds with its four breaks. It installs the pinned
Java and TLC the first time, checks the model, then applies each break in `breaks.json` and
expects TLC to report the property it names. Any other result fails.

## Read a violation

Read TLC's output with `/statechart` (it charts a model in `formal/` and gives the shortest path
to each broken rule). Retell the path to the user as steps in the code's words, one line each,
with the task's status, owner and epoch after each. Each action is one of these:

| Action | Code |
|---|---|
| `UserAsks` | `prompt.submit` through `Agent.run`: `tasks.begin` (running, epoch 1), `run_admission.not_started` is None, `LiveSession.start_run` |
| `UserStops` | `task_methods.stop`: `tasks.stop` (stopped, stop_requested, owner and epoch kept), `desk.withdraw_task`, `LiveSession.interrupt` |
| `UserContinues` | `task_methods.continue_task` or `_try_again`: refused for `waits.ENDED_BY_THE_REP` and a step to reconcile, then `tasks.continue_task` |
| `UserDecidesCard`, `CardSettles` | `ApprovalDesk.decide`; the card settling and `action_reviews.settle` waking work waiting for `approval` |
| `Claim` | `TaskRecovery.take_up_ready` and `_take_up`: `session.running` checked, `tasks.claim` (new epoch), then `_start` or `await reconcile` |
| `ReconcileWaits`, `ReconcileClears`, `ReconcileRaises` | after `await reconcile`: `tasks.finish(claimed, "waiting")`; `_start`; `take_up_ready`'s `except` and `_fail` (`tasks.fail`) |
| `RunBegins` | `_task_events` starting: `run_record.begun`, `runs.begin` (ending NULL) |
| `ProposesCard` | a tool's card (`approvals.create_card`), its step started only while `tasks.owned` |
| `BudgetRunsOut` | `task_suspension.suspend_family` from `youtube_quota`, `research_charges`, `computer_costs.admit` or the upkeep's hours |
| `LeaseRunsOut` | the 60 s lease passing: the engine gone, holding no run of it (`heartbeat`'s `active_ids`), or its loop stalled |
| `RunEnds` | the run's last event in `_task_events`: `loop._turns`' `task_endings.lost` and `stops_at_its_turn`, then `task_endings.yielded` (`tasks.requeue`) or `finished` (`tasks.finish`, then `tasks.stop` for a stopped end); superseded when `same_execution` fails |
| `RunRecorded` | `_task_events`' `finally`: `run_record.ended` (`runs.end`), then `LiveSession._forward`'s `finally` frees the chat |
| `Crash` | the engine killed: its runs stop where they are, a step may be left to reconcile |
| `StartUp` | `app._profile_database` before any work: `run_record.settle_interrupted` ends each run left going `cancelled` |

Then replay the trace against the code, step by step. If a step can't happen in the code (an
await the model splits that the code doesn't have, a fence the model leaves out), the model is
wrong: fix the model and say what was wrong. If every step can happen, it is a bug: reproduce it
in `tests/store/test_task_moves.py`, which drives these writers on a real profile database, fix
it there, and keep the property as it is.

## Update it

When covered code changed:

1. Read the change against the actions above. Formatting, names and logging change nothing:
   go to step 4.
2. Change the model so each action again matches its code. What the code does without an
   `await` between is one action, and a `lifecycle.move` or fenced `UPDATE` is one atomic write:
   don't split it or merge it. A new await between reading the row and writing it is a new
   action, with the user's Stop, Continue and a restart able to come between.
3. Change a property only when the promise changed on purpose, and say where (the ADR, the
   commit). Add a break for any new fence the code adds.
4. `uv run python scripts/formal.py check task_runs`, commit the code, then
   `uv run python scripts/formal.py covers --update`, which rehashes the covered code of every
   model and moves `sync` to HEAD, and commit the record on its own, so `sync` names a commit on
   the branch. Move it only after the model describes the code at HEAD.

For drift across many commits, use `/maintain-formal-verification-skill`. The user's flow chart
in `formal/task_runs/flow/` is drawn from this model; its `README.md` says how to draw it again
after a change.

## What it leaves out

- Subagents: a parent's Stop stopping its helpers (`stop_descendants`), the helpers a claim
  carries on, and `children` waits. One task stands for each. So does a helper waiting on the
  user's Hand back: the user's Stop of the work above it leaves it and that work as they were
  (`tasks.stop`'s `keeping_hand_overs`, `held_hand_overs`), its running turn cut short to wait on
  the helper again (`loop._turns`' `hand_over`, `docs/guides/harness/stop.md`). The model's
  `UserStops` is a Stop of a task with no such helper, which `tasks.stop` stops as before.
- The other unfinished-only writers that wait or wake work (`wake_waiting`, `hold_for_access`,
  `wait_on_the_rep`, the retries, checkpoints, routine pauses, `fence`): each is fenced on the
  status it moves from, as `CardSettles` is, and none has an await inside.
- A run queued instead of started (`run_admission.not_started`), the queue limits, Forget
  everything's hold, and routines' fences on take-up (`_held`).
- A card whose outcome is unknown (`action_reviews.settle` putting a chat turn back to waiting
  for `reconciliation`), more than one card, and a typed "send it".
- A clean stop (`engine_stop.yield_runs`, `release_owner`): a kill leaves the most behind, and
  the runs a clean stop doesn't end in time are left as a kill leaves them.
- Task steps running once: a killed engine's started step is only the flag that sends take-up
  to reconcile.
- The model checks a bound: 3 runs, one restart, two presses, one allowance.
