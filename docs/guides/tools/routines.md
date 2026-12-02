# Routines and briefs

UpdateRoutine and the routine controls, routine memory, reusing a chat's work, brief workflows and routines Atlas schedules itself. Moved from `atlas/tools/AGENTS.md`.

## Chat routine controls

`routines.py` offers `UpdateRoutine` (old name `routine`; create, get, update, pause, resume,
delete, and run, which only the user's own conversations may use) in chat, Compose, a card's
discussion and every run of Atlas's own, and `ReadRoutineSource` in chat
(.scratch/routines-rework/issues/06-runs-manage-routines.md). It takes Grok Bot's shape and
description (.scratch/atlas-harness-v2/spec.md, Routine tool): `prompt` (the routine's instruction;
old argument `instruction`), `schedule` (a 5-field cron in the user's local time, or @hourly,
@daily, @weekly or "@every 2h", kept as its cron, `schedules.cron_of`) or `trigger` (`type` event,
an app event as the old `event` argument wrote it, which a trigger with no type is read as; or
page, feed or hacker_news, watched on the schedule), `enabled`, and `timing` exact or flexible with
`earlyMinutes` and `lateMinutes`. Atlas keeps `at`, `ends_at`, `next_run`, `goal`, `open_item_id`,
`research_poll_seconds` and action run; there is no `timezone` (a routine on a place's time the
user named, saved on Routines, keeps it). A new routine is flexible, 15 minutes each way, a dated
one-off exact; a change that names no timing keeps the routine's (`store.routines.Timing`). Its
result is the routine as saved: prompt, schedule, trigger, timing, end date and next run on its
own clock (`next_run`), which the user is told. A change from a run someone else's message
started is held on a card it declares (`held_card`: Allow once and Deny, never always). Routines
save with no yes once the run read the writing-routines skill (`skills/writing-routines/`,
docs/adr/2026-10-29-routines-save-without-a-yes.md); the tool's description says to read it first
and to offer a routine in one sentence when unsure the user wants one. A one-off's `at` is its
local date and time, which the engine turns into its moment. `UpdateRoutine` passes the gate
before acting like other consequential calls (its `get` is no act). `connected.using` carries explicit admitted routine connection ids into provider reach;
children inherit the root selection. Ordinary chat and legacy routines retain their prior access.
A delete or pause also names, in `open_items` and `rolodex_pages`, what may count on the routine:
the open Open items and Rolodex pages, at most 20 of each, whose words name it or, for a one-off,
the time and day it was to run (9am, 09:00, at 9; 27 Nov), matched in code
(`api/reminder_items.py`; the pages are read off the event loop, `store/rolodex_mentions.py`). A
recurring routine is matched by its name alone. Its message tells the model to write each one that
counts on it so it says there is no reminder any more, or that it is paused (ESO-526).

## Routine memory and monitoring

See `docs/specs/2026-10-11-routine-memory-and-monitoring.md`. All routines receive scoped memory
through scheduler admission; `UpdateRoutineProgress` is available only to the owning root proactive
execution. Its `delivered` action reads the full text of what the routine delivered over the past
7 days (`store.routine_deliveries`); that read is not routine memory and never resets. Transactional successful completion commits staged progress; failure/Stop retains
unfinished evidence. Explicit monitoring settings travel through the shared proposal contract.
Fresh public-page comparisons run asynchronously before model dispatch, with separate observed
and handled snapshots. Quiet completed checks remain in routine history and omit default
Approvals cards/notifications; failures, questions and deliverables remain visible.

Reusing completed chat work: see `docs/specs/2026-10-11-chat-task-to-routine.md` (its recipes are gone: a routine is four
fields, `.scratch/routines-rework/issues/04-routine-is-four-fields.md`). Root chat has a bounded
`ReadRoutineSource` read of completed root tasks in that chat; ambiguous reads return candidates for
clarification. Recorded source choices, results and retained-file previews are historical
evidence, never inputs: what to gather fresh each run and how to present it go into the routine's
instruction (`UpdateRoutine`). Instruction edits reset memory, timing/title edits preserve it.

## Brief workflows

See `docs/specs/2026-10-12-brief-skills-and-delivery.md`: effective personal skills replace bundled
brief packages completely, with enforced source queries. Built-in routine occurrences produce
morning, pre-meeting and transcript-ready write-ups through independent durable Tasks. Completed
Markdown is retained for document readers, meeting context and notification destinations. A
brief's run calls `SetBriefCategory` (`tools/briefs.py`) once before its final answer: the card's
Grow, Save or Answer with a reason, and for a morning brief its `headline`, one line on what today
is about, kept as the brief's title (`store.briefs.title_by_headline`). The call is refused whole when a
meeting's brief gives a headline (it keeps its meeting's name) or when the reason or headline
names a dollar figure nothing the brief read writes. A meeting's brief on its schedule, handed the
brief the user was last given of the meeting (`last_time`), may set `quiet` when nothing changed
since that matters to the meeting: the call records the Coordinator's drop for it at once, so it
brings no card and is no document, the routines' quiet run made a brief's; one the user asked for,
a meeting's first brief (no earlier one to compare with, `briefs.set_against_last_time`) and the
morning brief are refused it. Each call says whether the brief is quiet: `quiet` left out or null
is false, and a later call without it takes back a quiet the run set
(`coordinator_reports.take_back_drop`).

## Automatic routines (2026-10-13)

See `docs/adr/2026-10-13-atlas-schedules-routines-from-any-work.md` and
`.scratch/atlas-self-scheduling/spec.md`. `UpdateRoutine` with a goal saves goal-bounded future
work through the shared engine tool port from chat, Compose, routines, events and narrowed
subagents. The gate before acting and ownership fences still apply; model arguments cannot select
an authority source. A run moves its own goal's next check with `UpdateRoutine` update and ends it with
delete; inherited deadlines constrain changes.

Origins and scope survive chat deletion. Same-dispatch recovery is separate from conservative
subject/instruction/trigger/end-date matching; reuse retains all origin links and intersects their
limits. Stop cancels same-goal derived work transitively; successful completion preserves it.
Pause fences derived work, resume skips expired slots, and stopped goals require new user direction.
Material user edits detach obsolete derivation links and reset scope; timing/title edits keep memory.

Occurrence identities persist privately at admission. A run says itself whether it is quiet
(the structured UpdateRoutineProgress outcome; an Open item's check starts quiet), from what its
instruction asks for. Reminders, requested deliverables, questions, published results/actions and
meaningful failures surface the same occurrence on Approvals. Temporary reads retry durably with bounded backoff; unchanged work and recoverable
retries send no notice. Research can precede a separately persisted card-delivery time. The
Routines details expose reason, origins, end constraints and Stop. Live-model and server acceptance
are tracked separately from scripted behavior evidence in the feature verification document.
