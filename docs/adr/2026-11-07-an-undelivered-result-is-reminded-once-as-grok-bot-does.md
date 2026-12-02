# An undelivered result is reminded once, as Grok Bot does

Amends [Atlas talks only through SendToUser](2026-11-02-atlas-talks-only-through-send-to-user.md)
and [A silent turn is reminded to send, as Grok Bot does](2026-11-04-a-silent-turn-is-reminded-to-send-as-grok-bot-does.md).

In a chat turn the user opened, by typing or by a click on a chat card, a run that sent a progress
update, kept working and then ended on plain words with no call is told once that nobody saw
them, and makes one more call. This is Grok
Bot's undelivered-reply step reminder (`createUndeliveredReplyStepReminder` and
`turnEndedOnTextAfterProgress`,
`~/code/grok-re/system-prompt/source-ce1748b/grok-bot-harness/src/runner/reminders/undelivered-reply-step-reminder.ts`;
`~/code/grok-re/system-prompt/page-check/longtasks.md:61-64`), in its own words, with Atlas's tool
names (`atlas/harness/undelivered_reply.py`).

- **When.** The latest `SendToUser` that worked didn't end the turn, and work was done beside it or
  after it. Work is any call but `SendToUser`, `ReactToMessage`, `SetStatus` and `TodoWrite`, as
  Grok Bot counts it, so an Open items write counts. Words that repeat a message the turn sent are
  no result.
- **A click's wake.** A decision on a chat card wakes Atlas in that chat with words for the model
  alone (a hidden wake). Grok Bot says such a turn "needs a reply" through a real `SendToUser`
  call (`hiddenClickReplyReminder`, PR #166 `cards/CARD-PRESSES.md` 214-218), and Atlas's wake
  now says so too. It counts as a turn the user opened, so the rule above covers it. A wake that
  ended on words with nothing sent and no reaction is also told once, because its words are the
  reply the wake asked for (L-03, 2026-11-07: Allow on a Rolodex delete, then "Done — Sam Cole's
  page is gone…" as plain text). Any other turn Atlas opens itself is never reminded, but a chat
  run a helper's report woke, since
  `docs/adr/2026-11-16-a-woken-runs-words-reach-the-user-only-through-send-to-user.md`.
- **What it says.** Grok Bot's stay-quiet wording: send it now with `end_turn: true` if it is the
  answer, or end the turn with no text if it was only a note. A wake that sent nothing gets Grok
  Bot's undelivered-text nudge instead (`UNDELIVERED_TEXT_NUDGE_BODY`,
  `~/code/grok-re/static/sand-host/x-ce1748b/sand-host/sand-eval-runner.cjs:664412`): nobody saw
  the words, so send them now.
- **Where.** It is the Task note's request after the reply, as the to-do reminder is, so the
  conversation is still written once.
- **After it.** When the model still ends on words, they are sent for it (`MessageComplete
  .told_to_send`) and the run is marked `unsent_answer`. When it ends with no words, the words it
  wrote before the reminder go through the unsent-answer fallback as before. So the reminder can
  add a delivery but never take one away.

Grok Bot keeps this reminder behind a switch that is off by default (`finalSendAfterProgress`).
Atlas has it on and has no switch. In the 2026-11-06 runs, 21 of 43, 25 of 49 and 29 of 47 chat
runs ended on plain text. Several lost their result because it came after a message that only
said Atlas was working (E010, E011, F108 in the verification results).

## Considered options

- **Send every ending's words.** Rejected. A model often closes with a private note after its
  final message, as Grok Bot's prompt tells it to. Sending every note would double answers (A36).
- **Remind every plain-text ending, a turn with no send included.** Rejected for typed turns.
  Grok Bot's in-loop reminder covers only the result after a progress update. The fallback already
  delivers a typed turn that never sent, and a reminder there would add a model call to about
  half of all chats. A click's wake is the exception above: it happens only after a click, and
  Grok Bot's own wake text already asks for a `SendToUser` reply.
