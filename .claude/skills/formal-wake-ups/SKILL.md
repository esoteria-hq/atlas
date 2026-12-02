---
name: formal-wake-ups
description: "Check a change to Atlas's proactive work on an Open item (an app's Wake-up, the Round's StartWakeUp, a due Next check and its Comeback) against the TLA+ model in formal/wake_ups. Use when `scripts/formal.py covers` names next_check_wakes, comebacks, next_checks, open_item_runs, event_dispatch, events.enqueue, observations' receive, admit or cancel, ambient_decision, task_recovery's pickup, event_context._refresh, forget_session, resume_with_message or round_wake_ups; or when asked whether one email can start two Wake-ups, two runs can work one item at once, or a due check can be lost, dropped or cut short."
---

# The Wake-ups model

`formal/wake_ups/WakeUps.tla` describes Atlas's own work on one Open item
(`docs/adr/2026-11-05-the-round-starts-wake-ups.md`,
`docs/adr/2026-11-15-a-due-next-check-starts-a-wake-up.md`,
`docs/adr/2026-11-16-a-due-check-on-a-chats-item-comes-back-in-that-chat.md`,
`docs/adr/2026-11-15-one-run-per-open-item.md`): a new email the Decision model lets through
starts a Wake-up, the hourly Round starts one for the item, and the item's Next check comes back to
the user's chat that opened it (a Comeback) or starts a Wake-up. TLC checks every order of those
steps with the user writing in the chat, cutting it, deleting it, stopping a check or resuming
the item, runs waiting on their helpers, a busy model's retry or the user, and one engine restart,
over two ticks of the clock: 3.8 million states, about a minute, then its eleven breaks.

The properties, in the user's words:

- **OneWakeUpPerEmail**: one new email starts at most one Wake-up, however often it reaches Atlas
  and however the Decision model's calls on it interleave.
- **OneRunAtATime**: Atlas never works one Open item in two runs at once: no run of its own
  writes the item while another is at work on it.
- **NoCheckLeftBehind**: while an item's Next check is due, its row is still to be written, or
  the work it started is unfinished, or the chat's deletion that took it is still handing it back.
- **NoCheckDropped**: a Next check that came due is looked at; Atlas never clears one no run
  started for.
- **NeverStoppedByItsOwnCheck**: a check's run that sets or clears its item's Next check carries
  on; it is never stopped because of the check it set or cleared itself.
- **RetryGoesFirst**: a run waiting on a busy model's retry keeps its item until the model answers
  it: work parked behind it never starts first, even once the retry is due and the run waits
  ready, unless that work carries on a retry too (ESO-204, the ADR's "A busy model's retry holds
  until the model answers it").
- **NothingWaitsInACircle**: of two pieces of work waiting to be picked up, never does each hold
  the other.

## What it found, fixed

The model found three bugs (2026-11-18), each fixed with a test that replays its trace against
the engine. Their breaks in `breaks.json` put the old code back.

1. **NoCheckDropped**. `next_checks._rearm` kept a Next check only when it was later than now. A
   check's run that set a later check and was still running when it came due (waiting on a
   helper, a command or a busy model) cleared it as it ended, and the Wake-up `start_due` had
   admitted for it was fenced at pickup. Trace: `CheckComesDue`, `Pickup(1)`,
   `RunWritesItem(1, 2)`, `Tick`, `RunEnds(1, "completed")`. Now the end keeps a Next check
   written since its row fired (`next_checks._later`). Test:
   `tests/api/test_a_check_keeps_the_next_check_it_set.py`, the check that came due while its run
   ran.
2. **NeverStoppedByItsOwnCheck**. `next_checks.current`, asked by `event_context._refresh` at
   every pickup, held the row to the check time it fired for, whoever moved it, so a check's run
   that set its item's Next check and then waited on a busy model, its helpers or the user, or
   lost its engine, was stopped when it carried on. Trace: `CheckComesDue`, `Pickup(1)`,
   `RunWritesItem(1, 2)`, `Restart` (or `RunGoesBusy(1)`, `BusyEnds(1)`), `Pickup(1)`. Now only a
   Next check other work moved lets the row go (`next_checks._set_by_its_own_work`). Test: the
   same file, the check that carries on after a busy model.
3. **NoCheckLeftBehind**. `task_cleanup.forget_session` stops a deleted chat's Comeback before
   its awaits and hands the check back after them; an engine stopped in between left the check
   due with its row taken by a stopped turn, and `start_due` skipped it on every pass. Trace:
   `CheckComesDue` (a Comeback), `UserDeletesChat`, `Restart`. Now the next engine hands such
   checks back as it starts (`comebacks.hand_back_left`, from the rows `leaving` marked). Test:
   `tests/api/test_a_deleted_chats_check_survives_a_restart.py`.

A fourth, found in code review (ESO-238), is the second's sibling: `_set_by_its_own_work` let a
row through only for a Next check its work moved, never one it cleared, so a check's run that left
its item waiting for news and then waited was stopped as it carried on. The model's runs could
only move a check or close the item, so it never cleared one. `RunWritesItem(t, NoCheck)` now
clears it, and the break "fenced by the check it cleared" puts the old code back. Trace:
`Tick`, `CheckComesDue`, `Pickup(1)`, `RunWritesItem(1, NoCheck)`, `Restart` (or
`RunGoesBusy(1)`, `BusyEnds(1)`), `Pickup(1)`. Test: `tests/api/test_a_check_keeps_the_next_check_it_set.py`, the check that
cleared its item's Next check and carries on after a busy model.

## Does the change touch it

`covers.json` lists the code the model describes. `scripts/formal.py covers` (in `python-static`
and the pre-push check) fails when any of it changed since `covers.json`'s `sync` commit. A change
elsewhere that starts, holds, fences, ends or hands back a Wake-up, a Round's start or a check's
work through a new path touches it too: read the actions below and decide.

## Run it

```
uv run python scripts/formal.py check wake_ups
```

It installs the pinned Java and TLC the first time, checks the model, then applies each break in
`breaks.json` and expects TLC to report the property it names. Any other result fails.

## Read a violation

TLC prints the shortest trace to the bad state. Retell it to the user as steps in the code's
words, one line each, with what changed after each: the item's Next check, each task's status,
the chat's newest turn. To see a trace or the user's flow as a chart, use `/statechart`; the
flow's own chart and how to draw it again are in `formal/wake_ups/flow/`. Each action is one of
these (task ids: 1 and 2 are the work each check time's firing started, 100 the email's Wake-up,
101 the Round's, 102 the user's turn in the chat):

| Action | Code |
|---|---|
| `Tick` | time passes |
| `CheckComesDue` | `next_check_wakes.start_due`: `_started`, `comebacks.destination`, then `_come_back` (`chat_wakes.own_turn`, `observations.admit`) or `event_dispatch.enqueue` |
| `Pickup` | `task_recovery._take_up`: `_held` (`comebacks.behind_the_user`, `open_item_runs.held_by`), `tasks.claim`, then `event_context._refresh` (`next_checks.current`, `round_wake_ups.followed`), `tasks.fence` when not current |
| `RunWritesItem` | UpdateOpenItems (a later Next check, or none: "waits for news") or its close, or PublishResultCard `closes_item`, after dispatch's `open_item_runs.touch` |
| `EmailRunReachesItem` | `open_item_runs.touch` for a call that reads or names the item |
| `RunGoesBusy(t, on)`, `BusyEnds` | a wait in `waits.ON_ITS_WAY` (`on` helpers: its helpers or a command, after the model answered) or `RESUMING` (`on` model: `task_progress.defer` writes the `task_retries` row); `tasks.wake_waiting`, or `task_progress.wake` for a due retry, the row kept |
| `ModelAnswers` | `loop._turns`: the model answers the run's call after a retry, `task_progress.reset_retry`; until then a ready task with the row is at work (`open_item_runs._at_work_on`'s `task_progress.RETRYING`), except to `held_by` for a task carrying on a retry itself |
| `RunAsks`, `UserAnswers` | a question or a card; `continue_task`, or for a Comeback `task_admission.resume_with_message`, which claims it past pickup |
| `RunEnds` | `tasks.finish`, with `next_checks.completed` or `_ended_failed` and `failed`, both `_rearm` |
| `RoundStartsWakeUp` | `api.round_wake_ups.start` (`_refused`, `round_wake_ups.work_on`), `event_dispatch.enqueue` |
| `EmailArrives` | `observations.receive` |
| `DecisionModelAsked`, `DecisionModelAnswers` | `ambient_decision.check`, `_decide` (`observations.cancel` when asleep); a change an item the user asked Atlas to watch cites is recorded awake with no call, and the model's email is cited by none |
| `WakeUpAdmitted` | `event_dispatch.enqueue`, `events.enqueue` (`receipt.admitted`) |
| `UserWrites(cut)` | `api.ws._start_run`; with a cut, `comebacks.cut_away` and `hand_back` |
| `UserStops` | `task_methods.stop`: `tasks.stop`, `next_checks.stopped_by_user` (`stopped_with` for a Comeback) |
| `UserResumes` | `next_checks.resume` |
| `UserDeletesChat`, `ChatDeletionHandsBack` | `task_cleanup.forget_session`: `comebacks.leaving` and `delete_task` before its awaits, `comebacks.hand_back` after |
| `Restart` | the engine stops: a running task loses its owner, the next engine claims it again |

Then replay the trace against the code, step by step. If a step can't happen in the code, the
model is wrong: fix the model and say what was wrong. If every step can happen, it is a bug:
reproduce it with a test against the engine (`tests/api/test_a_due_next_check_starts_a_wake_up.py`
and `tests/api/comeback_chats.py` drive checks, Comebacks and the clock;
`tests/api/test_one_run_per_open_item.py` drives Wake-ups on one item), fix it there, and keep the
property as it is.

## Update it

When covered code changed:

1. Read the change against the actions above. Formatting, names and logging change nothing:
   go to step 4.
2. Change the model so each action again matches its code. What the code does without an
   `await` between is one action; don't split it or merge it.
3. Change a property only when the promise changed on purpose, and say where (the ADR, the
   commit). Add a break for any new check the code makes.
4. `scripts/formal.py check wake_ups`, commit the code, then `scripts/formal.py covers --update`,
   which rehashes the covered code and moves `sync` to HEAD in every model's record. Keep only
   the records whose models you confirmed, and commit `covers.json` on its own, so `sync` names a
   commit on the branch. Move it only after the model describes the code at HEAD.

For drift across many commits, use `/maintain-formal-verification-skill`.

## What it leaves out

- One Open item, one email, one Round, two check times and one restart; a run writes the item
  once. The email's thread is one no item cites; an email on the item's own thread is held from
  the start by the same keys.
- The Decision model's steps come before the item's first step (they touch nothing else, so
  every other order reaches the same states); the enqueue that admits the Wake-up comes at any
  time.
- Proactivity off, a full queue and the quarter of places for checks (`next_checks.room`): each
  only holds work back.
- Helpers: a helper never waits and what it reaches is its root's, as the ADR decides, so it can
  act on an item while other work runs there. The user's Stop of work whose helper waits on their
  Hand back leaves both as they were (`tasks.stop`'s `keeping_hand_overs`): the item stays
  followed and its work unfinished until the Hand back. `UserStops` is a Stop of work with no such
  helper.
- A busy model's retry for the email's and the Round's Wake-ups: only a check's work goes busy,
  which is enough for work on the item to be parked behind a retry.
- A Comeback the user's message carries on after it was given back ready (`resume_with_message`
  claims a ready task with a checkpoint); the model only lets the user's message start a new turn
  beside a Comeback that never ran.
- A live lease after a restart (60 seconds): the model lets the next engine take a running task
  at once.
- The user's own turn writing the item, Dismiss, Try again, Bring back and a goal's end date
  (`end_passed`); each writes the Next check as `UserResumes` or a run does.
- Where a Wake-up's card goes and what a Comeback says: the model counts runs and checks, not
  their words.

## Known gap

Two Decision model calls on one email can disagree: a pass and a second delivery both ask it
(`ambient_decision._decided_here` finds no decision recorded yet), and when the second says no
before the first one's yes is enqueued, `observations.cancel` takes the change and no Wake-up
starts. The model allows it and the flow chart shows it ("Wake-up waits to start → Left
asleep"); no property forbids it. Left as it is (2026-11-18).
