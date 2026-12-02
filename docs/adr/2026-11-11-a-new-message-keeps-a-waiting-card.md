# A new message keeps a waiting card

A card the user can still press (a draft, a website send, a quote) stays pressable when they
write again in its chat, or answer Atlas's question, or Atlas steers the Subagent that made it. A
direction the user gives the card's task after the card adds to the directions it was made under
and decides nothing about it (`store.action_reviews.check`). What still ends it: Stop, the
user's own Discard or Dismiss, a newer draft of the same thing replacing it, and an approval
card's own rule that the next message cancels it
(`docs/adr/2026-10-30-chat-cards-follow-grok-bots-card-workflow.md`). A newer draft of the same
email replacing the waiting one is Atlas's own rule, kept from before: Grok Bot has no superseded
state and leaves the older card live and sendable
(`~/code/atlas-studies/grokbot/prompts/real-system-prompt/cards/CARD-STATES-AND-RELIABILITY.md:432`).

Before, a card was bound to the exact list of the user's directions, and any later one made it
read "This card's task was stopped or changed. Ask for a fresh card." with its Send refused. So
asking for Dana in a second message while Rosa's website card waited killed Rosa's card, and
"yes, pay it" after a quote stopped its Pay while Atlas told the user to press it. The user had
the exact card in front of them; their press is the decision on it.

Grok Bot keeps a draft's Send after the turn moves on: "Draft: Send still works later; the card
holds its own verified route" (`~/code/atlas-studies/grokbot/prompts/real-system-prompt/cards/CARD-PRESSES.md:660`),
and only a request to stop supersedes the work before it
(`~/code/atlas-studies/grokbot/updates-2026-11-09/chat-evidence/system-prompt-00b0aa1.md:117`).

## Considered Options

- **Keep the exact-directions binding, and refresh the card on a new message**
  (`.scratch/card-reliability/issues/03-refresh-retained-drafts.md`). Rejected: it still takes
  the card away from a user who said nothing about it, and needs a second review of what they
  already see.
- **Let code tell whether a message is about the card.** Rejected: only the model can read that.
  A message that changes the card gets a newer draft, which replaces the waiting one
  (`approvals.new_emails.replaces`, `api/one_reply`); one that cancels the work is a Stop, which
  Atlas carries out with StopSubagent, as Grok Bot does.

## Consequences

- A user who writes "actually, don't" without Stop leaves the card pressable until Atlas stops
  the work or the card is dismissed, as Grok Bot's card does.
- A correction that arrives while a card's action is under way (pressed, or let go by a rule or
  Auto Review) no longer cancels it; Stop still does. That holds for a tool whose calls aren't
  scope-checked: a scope-checked tool's call that a rule or Auto Review lets go still stops before
  it dispatches when the user's directions changed (`tools.registry.within_scope`), as does any
  action that goes with no card.
- Directions taken back (a Rerun replaying others) still refuse the card.
