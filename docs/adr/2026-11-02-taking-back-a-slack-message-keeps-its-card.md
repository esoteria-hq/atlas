# Taking back a Slack message keeps its card

Status: accepted; extends `2026-10-29-auto-review-checks-actions-under-a-code-floor.md`.

Atlas can now change a Slack message after sending it, as Grok Bot can (`EditOwnSlackMessage`,
`DeleteOwnSlackMessage`, `ReactToSlackMessage`, `SetSlackStatus`; `atlas/tools/slack_changes.py`).
An edit, a reaction and the user's status are writes other people see with no draft step, like a
comment on a Linear issue: each goes once Auto Review lets it, and keeps its card under Needs
approval, in a Subagent or a round, and with no reviewer in the run (`tool_effects.TELLS_PEOPLE`).

Taking back a message is different. Slack deletes it for everyone and it can't be restored, and
the people in the conversation may already have read it. The floor keeps destructive deletes on
their card whatever a rule, a permission level or Auto Review says, and a deleted message is one:
`slack_delete` is on the floor (`tool_effects.DELETES_FOR_GOOD`, `floor.clear_of_floor`), so it runs
only on the user's yes on its card, even when the user set that action to Always allow. An edit that
adds @channel, @here or a link to a private file keeps its card too, as a send with them would.

Edit and delete reach only a message Atlas itself posted (a sent `slack.send` card,
`store.approvals.slack_sent`). Slack would let the user's token change any message the user wrote,
but Atlas never rewrites what the user typed, nor anyone else's message.

**Considered Options**

- **Auto Review the delete like Grok Bot does.** Rejected: Grok Bot's floor is narrower than
  Atlas's, and Atlas's invariant keeps every destructive delete outside its own cloud computer on
  its card.
- **Let Always allow carry the delete.** Rejected for the same reason: Always allow skips Auto
  Review, never the floor.
- **Allow edits and deletes of any of the user's messages.** Rejected: the user didn't ask Atlas to
  manage their own typing, and a mistaken link would change words Atlas never wrote.

**Consequences**

- Two scopes join Atlas's Slack sign-in: `reactions:write` and `users.profile:write`
  (`chat:write` already edits and deletes). Slack's app configuration must list them before a
  release ships. A workspace connected before keeps working; a reaction or status there is refused
  with Slack's `missing_scope`, telling the user to connect the workspace again.
- A message Atlas posted through a card that later went missing from Slack reads as already taken
  back.
