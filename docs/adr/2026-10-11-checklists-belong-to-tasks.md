# Checklists belong to Tasks

Status: accepted. Amended by `docs/adr/2026-10-14-to-do-lists-continue-across-a-session.md`:
a new Task continues its session's newest list, and an open list prompts one reminder before
the final answer.

## Context

Compaction and checkpoints preserve authorized work, but reconstructing every outstanding step
from prose makes complex Task progress difficult to inspect and restore. The rep requested only
to-do lists now and deferred written plans, goal contracts and completion enforcement.

## Decision

Persist an optional ordered to-do list and monotonic revision against the existing Task.
The model chooses whether a checklist is useful through todo_list; simple requests need no
additional classification call, slash command or approval. Upserts preserve omitted items,
cancellation is explicit and reopening finished items requires a reason. Revision, execution
ownership, current direction and Stop fences protect writes.

The current bounded active preview is fresh Task context independently of compression and
checkpoints. Child lists are Task-local and inherit no additional provider permissions.
Typed read-only inspection supplies existing Task panels, without notification per update.

## Consequences

Checklist progress survives compaction and restart and remains inspectable after the Task ends.
Statuses and notes are model-recorded claims; they neither grant authority nor prove completion.
An unfinished item does not block the current completion path or add automatic continuation.
Routine memory, protected waits, quantum scheduling and accounting remain separate.
Limits bound lists and calls; larger work can use batches. General plans/goals can be designed
later without introducing a competing execution identity now.
