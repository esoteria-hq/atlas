# A woken run's words reach the user only through SendToUser

Amends [An undelivered result is reminded once, as Grok Bot does](2026-11-07-an-undelivered-result-is-reminded-once-as-grok-bot-does.md)
and [A chat tells every update and never narrates a wait](2026-11-11-a-chat-tells-every-update-and-never-narrates-a-wait.md).

A chat run that a helper's report woke and that ends on plain words with no `SendToUser` is now
told once that nobody saw them, and words it ends on after that stay private. Before, such a run
was never told, and the unsent-answer fallback sent its words to the user. In verify runs
`2026-11-11-05-58-10-22847` and `2026-11-16-10-22-33-50641` the woken run wrote "Nothing further to
add, so I'll stay quiet." and the user saw it in the chat. This is the option the 11-11 decision
left for later.

We follow Grok Bot: "Text you write as your reply never reaches the user. If nothing was owed,
send nothing." (`~/code/atlas-studies/grokbot/SEND-TO-USER.md:26`), and its revival rule tells a
woken run to tell the user with a `SendToUser`, or else stay silent (`GENERIC_REVIVAL_INSTRUCTION`,
`~/code/grok-re/system-prompt/source-ce1748b/grok-bot-harness/src/runner/subagent-revival-prompt.ts:112`).

- **Its turn is what it wrote since it woke.** The turn before it often ended on a send with
  `end_turn`, so the chat's history alone reads as the user's turn going on. The run counts from
  the session's newest message when it began (`RunContext.began_after`). A run that took in the
  user's words is the user's turn, reminded as any other.
- **What it is told.** One that sent and reacted nothing gets Grok Bot's stay-quiet wording, opened
  for a run a report woke (`undelivered_reply.UNSENT_REPORT_REPLY`): send it now with `end_turn:
  true` if it is the answer or news the user waits on, else end with no text. One that sent a
  message without ending the turn gets the reminders the 11-07 and 11-11 decisions give a turn the
  user opened, and `HELPERS_WAKE_YOU` while a sibling helper still works.
- **After it.** Every reminder to a woken run is private (`undelivered_reply.Due`): words it still
  ends on stay private, and so do the words before the reminder when it ends on none. A result
  reaches the user only through the send the reminder asks for.

A typed turn that sent nothing keeps its fallback, and a click's wake and a wake for news keep
their own rules: a Comeback that said nothing gets its own stay-quiet reminder, after which its
words stay private too ([A due check on a chat's item comes back in that chat](2026-11-16-a-due-check-on-a-chats-item-comes-back-in-that-chat.md)).
A run a helper's report woke is no wake for news, so this decision is what keeps its notes from
the user.

## Considered options

- **Keep the fallback for a woken run.** Rejected: the user sees Atlas's notes to itself, which
  Grok Bot never shows.
- **Keep a woken run's words private with no reminder.** Rejected: a woken run's result often
  comes as plain words (the Nike chat's did), and it would be lost. The reminder costs one short
  call on a woken run that ends on words, and lets the model send the result.
