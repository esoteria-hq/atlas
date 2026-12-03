# Task to-do lists

Atlas offers todo_list as optional progress tracking for complex work. The model decides when
a checklist helps with several steps, batches, multiple deliverables or delegation. Simple
questions, lookups and small drafts/edits can answer directly. No plan/goal command, planning
document, extra classification call or checklist approval is required.

## Stored progress

A to-do list belongs to one Task in the profile database. Items have stable IDs, text, one of
pending/in_progress/blocked/completed/cancelled, and an optional note. Updates preserve insertion
order and omitted items; cancel an item explicitly. Changing a completed/cancelled item's status
or its text requires a reason in its note. When the user's answer resumes a Task waiting on it,
Atlas marks its blocked items in progress, noted "The user answered; carrying on.", before the
model reads the list again; the model re-blocks any still held up by something else (live
2026-10-21 a step read that the user's choice was needed for 25 minutes after they answered).

A list holds at most 200 items. IDs are at most 64 characters, text 300 and notes 1,000. Larger
work uses batches. Credential redaction applies to decoded item text/notes before checklist calls enter history,
recorded steps or public events, including interrupted calls. Status is
recorded progress, not independently verified evidence.

## Model tool

todo_list read returns revision, total/status counts, an ordered page, offset and next_offset. offset is
nonnegative; default/maximum limit is 50. update requires expected_revision and 1–50 complete
item records. Duplicate IDs, invalid shapes/statuses, oversize fields and capacity overflow
reject the whole mutation. A changed mutation increments revision once; no-op preserves it.

The tool acts only on its invoking owned Task. Writes atomically check revision, current
authenticated direction, active owner/epoch, lease, Stop, protected waits and uncertain outcomes.
Old execution owners cannot overwrite newer progress. Existing call receipts prevent replay of
the same recorded tool call. Notes and checklist text never dispatch tools or expand authority.

## Continuity and surfaces

Each main request reads saved checklist revision/counts and up to eight active items, prioritizing
in-progress and blocked work. Read other items through the paginated tool. Old tool outputs and
summaries are historical snapshots; current user direction outranks all checklist data.

Compression/checkpoints do not rewrite list state. Restart and explicit Continue restore the
same Task's list. A new top-level Task in a session starts from a copy of the session's most
recently updated list, every item, status and note, under a fresh revision (Hermes's
`_hydrate_todo_store`; `docs/adr/2026-10-14-to-do-lists-continue-across-a-session.md`), so "now
do the other 20" continues it. Routine occurrences start independently in sessions of their own;
child Tasks own separate lists. Tool-using children receive the internal reader/progress capabilities without
widening provider tools; explicitly tool-free children remain tool-free.

The capability is available on tool-using chat, Compose, meeting asks, job/routine and event
surfaces. Existing frozen sessions refresh with the checklist policy marker while preserving
trigger instructions and child narrowing.

## Read-only inspection

task.todos reads a retained Task by ID with offset and limit (maximum 50). task.list and routine
Task snapshots include a bounded eight-item first-page preview, revision and counts. An absent
list appears as null; legacy Tasks need no conversion.

The shared Task panel displays read-only item text, statuses, notes and counts in chat, meeting
asks and routine execution details. Additional pages can be read. Loading/read failures are
distinguished from an empty list, and a new revision refreshes paging. Completed, failed and
stopped Tasks retain their list. Empty lists create no panel. There is no new Compose workflow
or notification for a checklist mutation.

## Deliberate limits

A completed item is the model's claim of progress. This feature does not add acceptance
contracts, judges or a completion gate. In particular, a pending list does not prevent the
existing harness from completing a Task: a reply that would end a run while items are pending or
in progress gets one reminder to settle them (completed, blocked with a reason, or cancelled),
and the answer after it ends the run whatever the list says
(`docs/adr/2026-10-14-to-do-lists-continue-across-a-session.md`). Routine processed-item commit,
quiet monitoring, Stop, sign-in Hand back, uncertain-action reconciliation, 90-call quantum,
compression thresholds and accounting remain unchanged.

The implementation tests use isolated profiles and scripted external peers. They establish
persistence/contracts, not live-model adoption or task quality. No paid evaluation or deployment
is implied.
