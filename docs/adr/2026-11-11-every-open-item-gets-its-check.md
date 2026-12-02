# Every Open item gets its check

Status: accepted (2026-11-11). Amends
[The round starts Wake-ups](2026-11-05-the-round-starts-wake-ups.md). Amended by
[A due Next check starts a Wake-up](2026-11-15-a-due-next-check-starts-a-wake-up.md): the check
is no routine any more, and the round's upkeep is gone.

Every Open item with a Next check gets its check, the one-off routine that looks at it again at
that time, whatever run made the item: a chat, a Wake-up, a round, a routine's run or first
discovery. An item whose Next check is none has no timer and stays open and followed, waiting for
news. The check's goal (`routine_automation.state`) follows its item's tracking, so an item is
stopped only by the user or by an explicit stop of its check, and the user's Resume restarts its
check's goal with it, past an end date its goal had too: the user's word to follow it again
outranks the date Atlas inherited. Each round slot's upkeep, before the round, gives any followed
item with a Next check and no check of its own its check, set as by the work that made the item,
which is due at once when overdue; an item whose check can't be set is logged and left, so it
never holds back the others or the round.

Checks start a few at a time, the longest overdue first. The scheduler and the round's upkeep
start one only while the checks running or waiting to start take less than a quarter of the places
for work at once (`execution.active_tasks`, 8 by default, so 2); the rest stay due and start as
those finish. Without it, every overdue check started on the next pass: first discovery's items
share a default deadline, so 15 to 30 could come due together at a deploy or after a new
connection, fill all 8 places, and the user's chat message read "Task queued. Atlas will continue
when a worker is available." A quarter leaves the places the user's own work needs; a
spacing in time instead was rejected, since a check would then wait even with places free.

Why: first discovery kept Open items without a check (a choice made 2026-10-18 so first research
set up no follow-up work), and an item made with "Next check: none" got a check whose goal was
saved as stopped, which the engine's next pass copied onto the item. Live on 2026-11-11,
your.name had four items 39 hours past their Next check with nothing set to run them, and
the item stopped that way came back stopped within a second of the user's Resume. Grok Bot keeps
no timer per tracked task: its proactive pass re-reads all open work on every run, so nothing is
forgotten (`~/code/atlas-studies/grokbot/updates-2026-11-09/proactivity.md:38, 77-78`). Atlas
keeps its per-item timers and adds the round's upkeep as the same kind of net.

## Considered options

- **Have the round's model start a Wake-up for an overdue item it reads.** Rejected: whether an
  item is ever looked at again would rest on the model's judgment, and the round already lists
  each item's check without acting on overdue ones.
- **Drop per-item checks and let the round re-read every item, as Grok Bot does.** Rejected for
  now: a check runs at the time the item named, and the round runs only through the user's day.

## Consequences

An item first discovery keeps runs its check like any other. A check the user asked for (Resume,
look again) waits for a place behind the checks already at work. Forget everything
deletes each check and keeps its runs, as it keeps routine runs, with none of the item's words
in the check, its runs' tasks and cards or their routine blocks; what a run delivered stays. An item made by a run that is gone
(no task to set the check as) is logged and left without one. One live item, stopped this way
before the fix, stays stopped until the user resumes it.
