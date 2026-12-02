# A press on a chat card carries the user's own run on

Status: accepted (2026-11-16).

When the user decides a card in their chat (a draft's Send, Allow or Deny on a held action, a
payment, an "Add rule?" press, Hand back after sending pages themselves), code wakes Atlas in
that chat with a hidden turn of its own (`api/chat_wakes.py`,
`docs/adr/2026-10-30-chat-cards-follow-grok-bots-card-workflow.md`). Its words are code's, so the
message is stored `from_atlas`, and `run_kind.started_by_the_user` read that as work someone
else's words began. Atlas's own actions already counted the wake as the user's request
(`execution_cards.origin`: a chat task is `user_request`), but memory and the Rolodex did not:
"Delete Raj, then note on Priya's page that she is my main contact" deleted Raj on the card's
Allow and then refused the rest of the ask ("This run began with someone else's words"), and a
memory save in the same wake waited in Heard. The Rolodex audit of 2026-11-16 reproduced it
(`.scratch/rolodex-audit-2026-11-16/issues/03-where-the-users-word-counts.md`).

Now a hidden wake in which a card the user decided is told (`approvals.reported_in` the wake's
message, `decided_by` set) is the user's own run: `started_by_the_user` holds, so its memory
saves keep and it may change Rolodex pages, `users_word` still checked against what the user
wrote in that chat. A hidden wake for news (a coding job's end, `chat_wakes.turn_to_tell`) tells
no card the user decided and stays Atlas's own, as news Atlas carries into a card's work does.

The trade-off: a draft the user dismissed earlier, whose outcome no turn has told yet, is told in
the next turn, and if that turn is a news wake it counts as the user's too. Dismissing is the
user's own press in that chat, and the news wake still has to quote them to change Left out,
labels or anything forgotten.

## Considered options

- **Accept `users_word` in any run in the user's chat.** Rejected: memory refuses it in a run
  other people's words began, since such a run may quote the user's chat without the user asking
  (`tools/memory.py`, `_users_word`); the Rolodex would disagree with memory.
- **Mark the wake's message as the user's (`from_atlas` false).** Rejected: its words are code's,
  and every reader of the user's own words (their directions, `users_word`, the memory upkeep)
  would take them as the user's.
