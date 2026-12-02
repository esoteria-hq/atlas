---
name: formal-routines
description: "Check a change to how a routine pauses, resumes, stops or starts its runs against the TLA+ model in formal/routines. Use when `scripts/formal.py covers` names routine code, when changing routine_states.py, routines.blocked, scheduler.enqueue or tick, the Routines page's Pause, Resume or Stop (api/routines.py change, stop), pause_tree, resume_tree, stop_tree, the pass that takes a run up (task_recovery), or Continue and Try again on a run, or when asked whether a paused routine can still run, two runs can overlap, or a routine can show on and never run."
---

# The routines model

`formal/routines/Routines.tla` describes one routine ("write me this every Friday") and its runs.
Its state lives in three stores that `atlas/store/routine_states.py` writes together:
`routines.enabled` (the switch on Routines, and whether the scheduler starts it),
`routine_automation.state` (the goal of a routine Atlas made) and `routine_controls` (the fence
the user's Pause or Stop puts on its runs). TLC checks every order of the scheduler admitting
runs, the pass taking them up, runs working, waiting and ending, the user's Pause, Resume, Edit
and Stop, the user's Stop and Try again on one run, a run stopping its own routine as it closes
its Open item, and a restart, for a routine of each kind (the user's own, Atlas's) with two runs
and app events (about 27,000 states, a few seconds).

The properties, in the user's words:

- **HeldStartsNothing**: a routine the user paused or stopped starts no run until they resume it:
  no new run, and no run that waited or that a restart cut off goes on. Only the run that stopped
  its own routine, closing its Open item, goes on, until the user stops the routine themselves.
- **OneRunAtATime**: at most one run of a routine works at a time.
- **StopperGoesOn**: the run that stopped its own routine keeps Continue and Try again; no Stop
  but the user's own holds it (`routine_stopped_by_its_run`,
  `docs/adr/2026-11-10-every-lifecycle-is-declared-once.md`).
- **OnMeansItRuns**: a routine Routines shows switched on has no Pause or Stop holding its runs,
  once the user's presses are done. An "on" routine whose runs never start looks fine and does
  nothing.

## What it found, now fixed

The model found two bugs, both fixed in 1dde9ef7:

1. **OnMeansItRuns**: a Resume pressed while a Pause still waited on the cloud computer left the
   user's own routine switched on with its runs fenced "paused". `routines.change` (Pause)
   switched the routine off and `_stop_runs` stopped its queued run, then awaited
   `computer.revoke_task`; the Resume ran whole meanwhile (switched on, no fence yet to lift);
   then the Pause's `pause_tree` fenced the runs and, the routine having no goal, left it on.
   Every run it admitted was held and every later occurrence skipped as "The previous occurrence
   is still active." The Pause now makes every write (`_stopped_runs`, `pause_tree`,
   `event_choices.controls`) before it awaits the cloud computer (`_revoked`,
   `_interrupt_tasks`). `tests/api/test_routine_pause_races.py` holds it. `PauseWaitsFirst =
   TRUE` describes the old code, and the break "the Pause waits on the cloud computer before it
   fences the runs" sets it.
2. **OneRunAtATime**: `routines.blocked` held a run only behind an *earlier* unfinished run, so
   Try again on a stopped run took it up beside a later run at work. It now also holds a run
   while a later run of its routine is at work (status 'running', its lease live at `now`, so
   after a restart the earlier run goes first and nothing waits on a run nobody works).
   `tests/store/test_routine_runs_one_at_a_time.py` holds it.

## Does the change touch it

`covers.json` lists the code the model describes. `scripts/formal.py covers` (in `python-static`
and the pre-push check) fails when any of it changed since `covers.json`'s `sync` commit. A change
elsewhere that starts a routine's run, holds or releases one, or writes `routines.enabled`,
`routine_automation.state` or `routine_controls` outside `routine_states` touches it too: read the
actions below and decide.

## Run it

```
uv run python scripts/formal.py check routines
```

It installs the pinned Java and TLC the first time, checks the model, then applies each break in
`breaks.json` and expects TLC to report the property it names. Any other result fails.

## Read a violation

TLC prints the shortest trace to the bad state. Retell it to the user as steps in the code's
words, one line each, with what changed after each (the switch, the goal, the fence, each run).
To see it as a chart of the user's flow, use the `/statechart` skill on the model (the flow chart
in `formal/routines/flow/` is one). Each action is one of these:

| Action | Code |
|---|---|
| `UserSetsUp` | `routine.save` (`api/routines.save_definition`), or `UpdateRoutine` in a chat; Atlas's own goal by `routine_automation.save` |
| `Admit` | `scheduler.tick` at the routine's time, or Run now (`api/routines.run`): `scheduler.enqueue`, "running" while `routines.active` |
| `EventArrives(r, o)` | an app's change: `event_dispatch.enqueue` (an Observation, `o`), `github_routines`, `linear_events`; `routines.attachable`/`attach` |
| `TakeUp` | `task_recovery._take_up`: `_held` (`routines.blocked`: the fence, an earlier unfinished run, a later run at work) and `tasks.claim`, then `first_message` |
| `Prepared` | `task_recovery._prepared` after an Observation's source is read: `_start` while `event_choices.current`, else `tasks.fence` |
| `RunEnds`, `RunWaits` | the run's end (`tasks.finish`); a wait on the user or a quiet retry (`routine_recovery.defer`) |
| `RetryWakes` | `routine_recovery.wake` |
| `UserStopsRun` | Stop on a run's card: `tasks.stop` |
| `Continue` | Continue or Try again: `task_methods.continue_task` (refused on `run_fence`), `tasks.continue_task` |
| `UserPauses` | `api/routines.change(enabled=False)` up to its first await: `UPDATE routines SET enabled=0`, `_stopped_runs(unstarted_only=True)`, `routine_automation.pause_tree` (`routine_states.pause`) |
| `PauseFences` | only with `PauseWaitsFirst`, the code before 1dde9ef7: the Pause's `pause_tree` after it awaited `computer.revoke_task` |
| `UserResumes` | `api/routines.change(enabled=True)`: `ended`, `_start_again` (`routine_states.switched_on`), `resume_tree` (`lift_pause`, `routine_states.resume`) |
| `UserStops` | `api/routines.stop`: `routine_automation.stop_tree`, `routine_states.stop` |
| `RunStopsOwnRoutine` | `open_item_routines.stop_for`: `stop_tree` keeping the run, recorded in `routine_stopped_by_its_run` |
| `UserEdits` | `save_definition` of a goal that ended: `routine_edits.synchronize`, `routine_states.renewed` |
| `Restart` | the engine stops: running runs are taken up again once their lease runs out (with `PauseWaitsFirst`, a Pause in flight never reached `pause_tree`) |

Then replay the trace against the code, step by step. If a step can't happen in the code, the
model is wrong: fix the model and say what was wrong. If every step can happen, it is a bug:
reproduce it with a test against the engine (`tests/api/test_routine_switch.py` drives the
switch; `tests/store/test_routine_states.py` the three stores), fix it there, and keep the
property as it is.

## Update it

When covered code changed:

1. Read the change against the actions above. Formatting, names and logging change nothing:
   go to step 4.
2. Change the model so each action again matches its code. What the code does without an
   `await` between is one action; don't split it or merge it. A new await inside a press splits
   its action in two, as the Pause's was (`PauseWaitsFirst`).
3. Change a property only when the promise changed on purpose, and say where (the ADR, the
   commit). Add a break for any new check the code makes.
4. `scripts/formal.py check routines`, commit the code, then `scripts/formal.py covers --update`,
   which rehashes the covered code and moves `sync` to HEAD, and commit the record on its own, so
   `sync` names a commit on the branch. Move it only after the model describes the code at HEAD.
   `covers --update` rewrites every model's record: commit only the ones you checked.

For drift across many commits, use `/maintain-formal-verification-skill`.

## What it leaves out

- Time: a schedule is always due, so lateness (`max_delay_seconds`, missed runs), flexible
  timing, the user's clock, end dates (`routine_recovery.expire`, the `expired` goal) and one-offs
  (`finish_one_off`, `completed`) are not modelled.
- Briefs (`brief:*`), whose runs may overlap by design, an Open item's check routines
  (`routine_states.hold`, `follow`), derived routines (`routine_origins`), Delete and restore,
  the queue's limits (`saturated`, `active_tasks`), `too_soon` and stuck routines.
- A run pausing or editing its own routine (`keeping` through `change` and `save_definition`),
  and an edit of a routine Atlas made whose goal is still live.
- A run's helpers. The user's Stop on a run's card leaves a helper waiting on their Hand back,
  and the run above it, as they were (`tasks.stop`'s `keeping_hand_overs`); `UserStopsRun` is a
  Stop of a run with no such helper.
- `event_choices.controls` at the end of a Pause or Resume (suspending and resuming Observation
  runs), and what a run writes: the model counts a run working, not its document.
- Two Pauses at once; a Pause is pressed only while the routine is on, a Resume only while it is
  off, as Routines offers them.
