# A chat tells every update and never narrates a wait

Amends [Atlas talks only through SendToUser](2026-11-02-atlas-talks-only-through-send-to-user.md)
and [An undelivered result is reminded once, as Grok Bot does](2026-11-07-an-undelivered-result-is-reminded-once-as-grok-bot-does.md).

Three live chats on 2026-11-07 to 09 went wrong around the same rules. In the F1 chat, Atlas sent
"lights out at 5:00 PM IST", then wrote "Quick correction… 22:30 IST" as plain words straight
after it. Words written right after a message counted as a repeat, so the correction stayed
private and the wrong time stood. In the VC dashboard chat once and the Nike chat three times, a
turn that started a Subagent ended on plain words. The undelivered-reply reminder fired, and the
model wrote "Waiting on the price research — nothing to report yet.", which was then sent. Behind
the helpers the user saw only the orb's dots for 4.5 minutes, asked "what's happening?", and Atlas
started a "no-op" helper to check on the first.

We follow Grok Bot on each point (`~/code/grok-re/system-prompt/latest-ce1748b/system-prompt.md`,
SP; `~/code/atlas-studies/grokbot/SUBAGENTS.md`).

- **A follow-up after a message is reminded, not hidden.** Several messages a turn are normal
  (SP:19), and a changed plan is a milestone worth an update (SP:6). When a turn's latest message
  didn't end it and the run then ends on new words with no work between, the run is told once
  that nobody saw them (`undelivered_reply.UNDELIVERED_AFTER_MESSAGE`): send them if they tell
  the user something new, such as a correction, else end with no text. Words it still ends on
  after this reminder stay private, and so do the words before it when it ends on none: with no
  work since the message, they are far likelier a closing note ("Sent the summary above.") than
  a lost result. The reminder after work, and its delivery, stay as they were. Words repeating a
  sent message are still no result. Whether a send ended the turn is SendToUser's own rule
  (`sent_message.ends_turn`): a storyboard or an unfinished file doesn't.
- **A turn that ends on its helpers says nothing more.** "After dispatching, tell the user you
  started, then keep working elsewhere or end the turn. You are revived when it finishes"
  (SP:115), and "plain assistant text is not delivery" (SP:119). A turn the user opened is
  reminded as any other, since Grok Bot counts a Task as work after a message
  (`isWorkToolCall`, `~/code/grok-re/static/sand-host/x-437606e/sand-host/sand-eval-runner.cjs:695458-695499`).
  While a Subagent of its task still works, or has its report to come, the reminder adds that
  they wake it and a wait is no news (`undelivered_reply.HELPERS_WAKE_YOU`), and only a send
  after it reaches the user: words it still ends on, and the words before it when it ends on
  none, stay private (`MessageComplete.told`). So a correction, or an answer from other work in
  the same turn, is sent by the model, and a waiting line is not. A turn that sent nothing keeps
  the unsent-answer fallback, since those words are its only acknowledgement, and words after a
  message the user sent into the run answer it and are delivered as before.
- **A woken run is Atlas's own turn.** A run a helper's report woke isn't reminded, as the 11-07
  decision says of every turn Atlas opens itself. Its result written as plain words goes through
  the unsent-answer fallback as on main, whether or not a sibling helper still works. Amended by
  `docs/adr/2026-11-16-a-woken-runs-words-reach-the-user-only-through-send-to-user.md`: a woken
  chat run is reminded, and its words after the reminder stay private.
- **The Status line stays while helpers work.** Grok Bot's line reads "is running background
  tasks" once its main turn ends with helpers running (SUBAGENTS.md:203-213). The chat's newest
  reply shows it while the job waits on its helpers, read from the job's wait, so a reload keeps
  it.
- **"What's happening?" is answered from CheckSubagent.** Grok Bot uses CheckSubagent "when the
  user asks about it" (SP:116). In a chat that clause says to answer the user's question about
  the work from CheckSubagent, and never to start a Subagent to check on another.

## How often it costs a call

The live server's chats (profile your.name, 2026-11-07 19:01 to 11-09 10:11 UTC, all its
chat history: 8 chats, 27 turns the user opened, read-only) were replayed through these rules.
20 of the 27 ended on plain words. 6 ended on words after a message and more work, which main
already reminds. 4 ended on words after a message with no work since, which the after-message
reminder adds: 15% of turns, 20% of plain-words endings. One of the four was the F1 correction;
three were waiting lines with a Subagent going ("I'll report back with the ranked list as soon as
the scan finishes."). Each needed the model's judgment, so the trigger isn't narrowed: one short
call on about one turn in seven. The six reminded after work show why words after the reminder
stay private while helpers work: the three real answers were sent again with SendToUser, and the
three that came back as plain words were all waiting lines ("Waiting on the research run to come
back.", "Waiting on the wrap-up.", "Waiting for the browser step to finish."), which the live
server then sent.

## Considered options

- **Deliver every follow-up written after a message.** Rejected. A model often closes with a
  private note after its message, and sending those would double answers (A36). The reminder
  lets the model judge.
- **Keep every word a turn that spoke ends on private while its helpers work, with no reminder.**
  Tried first on this branch and rejected. It swallowed an answer from other work in the same
  turn ("research these firms, and what's on my calendar tomorrow?"), a correction written after
  starting a helper to check, and a woken run's result while a sibling still worked. The engine
  can't tell those from a waiting line; the model can, once told.
- **Remind a woken run too, and keep its words private after it.** Grok Bot ends a wake with
  nothing new in silence (SP:118), and on main a woken run sent "I'm staying quiet rather than
  sending a second message" (verify run `2026-11-11-05-58-10-22847`). Left for later. A woken
  run's result often comes as plain words: the Nike chat's answer did, and only the fallback
  delivered it. A reminder there costs a call on most wakes. Taken on 2026-11-16
  (`docs/adr/2026-11-16-a-woken-runs-words-reach-the-user-only-through-send-to-user.md`).
- **Keep words after every reminder private, as Grok Bot does.** Not taken here. The live replay
  above favours it (three of three plain-words replies after the work reminder were waiting
  lines), but it reverses the 11-07 decision that the reminder never takes a delivery away, and
  needs its own decision.
