# Work nobody asked for does the work first

Status: accepted (2026-11-14). Amends
[Wake-ups read the chat's prompt](2026-11-04-wake-ups-read-the-chats-prompt.md) and
[Background runs read the chat's prompt](2026-11-03-background-runs-read-the-chats-prompt.md).

A Wake-up and an Open item's check (`RunKind.nobody_asked`) read their own Autonomy and their own
routines rule in place of the chat's. They do every part of the work they are allowed to, then
show what is ready or finish quietly, and bring the user a question only for what only the user
has (a decision, fact or file their tools couldn't find, or access only the user can give), after
the rest is done and once. They never offer a routine. The chat, a routine's run and a brief keep
the chat's sections: someone asked for that work, so "inside what the user asked for" and "offer
it in one sentence and wait for a yes" fit them.

Why: these runs read the chat's Autonomy beside their own sections, so one prompt said both "do
all the work you can now" and "offer it in one sentence and wait for a yes. Never start it on
your own", and "act without asking when the action is inside what the user asked for" in work
where nobody asked for anything. `.scratch/proactivity/spec.md` records the result: Atlas asking
instead of doing.

Three more sentences now agree with it:

- The sentence that every change to the user's shared documents or other systems "also goes on a
  card" is replaced by what the code already does
  ([Atlas's own actions go through Auto Review](2026-11-01-atlas-own-actions-go-through-auto-review.md)):
  the run makes the change with its tool, the user's settings and Auto Review decide whether it
  runs now or waits on its card, and what ran is reported as a result.
- `PublishResultCard` asks, before a card is made, whether it offers or asks to do work the run
  could do now, and sends the run back to do it.
- `optional_opportunity` marks a finding or prepared work the user may take or leave, never an
  offer to do the work; `your_move` names only what the user can do that Atlas can't.

Not done: a check in code that refuses an ask-only card. Grok Bot has none, and this change
removes the contradiction that caused the asking; the check is added only if real cards still ask.
Real cards still handed work back, so the check was added:
[A card of work nobody asked for hands the user nothing to do by hand](2026-11-16-a-card-of-work-nobody-asked-for-hands-back-nothing.md).
