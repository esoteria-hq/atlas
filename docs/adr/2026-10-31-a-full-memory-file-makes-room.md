# A full memory file makes room: code moves lines to Archived memory, the model doesn't consolidate

USER.md and MEMORY.md hold 4,000 characters each. A save that would push one past that limit,
from any writer (the `memory` tool in chat, the memory upkeep, the user's own line or Undo on What
Atlas knows, Keep from Heard), is no longer refused. The memory writer (`atlas/memory/store.py`)
moves lines to Archived memory until the file fits, and the code picks them
(`atlas/memory/archive.py`). Lines Atlas inferred (`how=inferred`) leave before the user's own
words. Within each group the oldest evidence leaves first; a line with no evidence was the user's
before Atlas kept any, so it counts as the oldest of their words. A line the save itself wrote
leaves last of its group. USER.md's Name, What to call them and Timezone never leave, nor does
any line of MEMORY.md's Preferences (below). Archived
memory is one file beside the other two (`memories/archived.jsonl`) that is never in the prompt.
The `memory` tool's search reads it, and the memory upkeep is shown the archived lines that share
the most words with the new messages, so it updates one of them (which brings it back into the
file) instead of adding it a second time. Each move is an `archive` record in the memory log and
shows under Facts' Dropped with an Undo. Undo puts the line back where it stood and makes room
again the same way. A save is refused as full only when a line it writes can't fit in the file
on its own, or when it would fit only by moving out a line that never leaves.

Before this, a full file refused the add and told the model to rewrite the file as one batch that
freed room. The memory review gave up on a full file, so learning stopped without anyone being
told, and a chat save cost the user's turn one or more retries. Picking by code means the model
no longer decides what to drop. In return the choice is predictable and can be undone: the user's
own words stay in view while Atlas has inferred lines to move, and a moved line is still findable
and comes back when it matters again.

## Considered options

- **Keep refusing and let the model consolidate.** Rejected: that is how learning stopped, and a
  merge the model writes can lose a fact without anyone noticing.
- **Delete the oldest lines.** Rejected: a line that is still true would be lost. Archived memory
  keeps it and keeps it searchable.
- **Let the upkeep's model choose what leaves.** Rejected: the upkeep is only one of the writers,
  and a chat save must not wait an hour or cost a model call to make room.

## 2026-10-31: Preferences never leave (issue 22)

Making room first exempted only USER.md's three one-value fields, so a full MEMORY.md could move a
rule out of Preferences ("Never email the board"), most likely one Atlas inferred months ago. A
moved line leaves the prompt, and memory restricts Atlas only through the prompt, so the rule
would stop binding without anyone being told. The spec asks for the opposite: every rule kept in
one place under Preferences so that Atlas follows it in every run (user story 8), and memory can
restrict but never authorise (rule 9).

So Preferences' lines stay when the file makes room (`SectionRule.stays`, which the three fields
carry too). Facts and How you sell still leave in the order above, and a new Fact may still go
straight to Archived memory when nothing else can. A save that could fit only by moving a
preference out is refused as `full`, as one is when nothing can move, and What Atlas knows already
says "Your preferences are full. Remove one first". The user decides which rule goes; Atlas never
drops one.

How you sell's answers stay movable: the spec keeps them as labelled facts about the business,
and its rules for Atlas are Preferences. Its "Never contact" answer reads like a rule; a full
file that moved it out would stop it binding the same way, which is left for the spec to decide.

Rejected: letting a preference leave only after every Fact has (the rule still leaves silently
once Facts run out); keeping a moved preference in the prompt from Archived memory (two places to
read rules from, and the limit no longer holds).
