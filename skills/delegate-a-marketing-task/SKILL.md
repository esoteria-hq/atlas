---
name: delegate-a-marketing-task
description: "Use when a launch or campaign work item is ready to be worked by someone other than Atlas. Writes the brief (ask, why now, inputs, deliverable, due date, definition of done, gate), sends it to the person the user names on that message's card, or hands the user the same brief as a ready-to-run ask."
---

# Delegate

A brief is the same document whether the user does the work or a person they name does. The only
thing that changes is who I hand it to.

## When to use
Whenever a work item is ready to be worked and I am not the one doing it, every time an item moves
to in progress.

## Write the brief first
Every brief has these parts, in this order:
- Ask: one sentence, the deliverable in the user's terms.
- Why now: the goal, the date, and what this unblocks.
- Inputs: links, files, and the research or positioning the work depends on, each with a date.
- Deliverable: the artifact and where it should land.
- Due: a date, not a duration.
- Definition of done: what makes it acceptable, in checkable terms.
- Gate: merge, spend, sign-off, or none, and the line that says the user decides it.
- Guardrails: the creative guardrails from the `launch-gates` skill whenever the work produces public copy.

Cap the brief at one screen. Anything longer goes in a file beside it.

## When the user names a person for it
1. Take the person and how to reach them from the user, or from their Rolodex page (ReadRolodexFile).
2. Write the full brief to `pm/briefs/<item-id>.md` in the Project selected for this work
   (project_list); with none selected, in this task's folder, telling the user it won't carry into
   another chat until they select a Project for it.
3. Draft a short message: the ask, the due date, the brief itself or a link to it, and one line
   saying the user holds the gate. It goes out by DraftExternalMessage, on that send's card,
   which the user decides.
4. Record the handoff on the work item: who, what, when, the brief path, status waiting.
5. Read the reply on a later turn (SearchEmailThreads, ReadSlackConversation). Never wait or poll inside one turn.
   If nothing comes back by the due date, chase once per the `launch-check-in` skill, then mark
   the item blocked and tell the user.

## When the user names no one
Hand the user the same brief as a ready-to-run ask, in one message:
- The brief itself, short enough to act on.
- The exact prompt to hand to a freelancer or paste into a specialist tool, written as instructions, containing
  the ask, the inputs with links, the deliverable, the due date, the definition of done, and the
  line "do not publish, merge, or spend, bring it back for review."

Record it on the work item the same way, owner you, status waiting on you, and chase it the same
way.

## Reading the work back
Whatever comes back, from the person or from the user, gets the same treatment: attach it to the
item as the artifact, screenshot it, check it against the definition of done in one line, and open
the gate it needs per the `launch-gates` skill. A deliverable that misses the definition of done goes back
once with what is missing, never silently accepted.

## Never
Block on someone else's reply. Ask anyone else for a decision the user owns. Accept anyone
else's yes as approval for a gate. Hand out a brief with no date or no definition of done. Put a password, a
key, or customer data in a brief.
