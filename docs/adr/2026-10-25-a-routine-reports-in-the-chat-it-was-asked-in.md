# A routine reports in the chat it was asked in

Status: superseded by `2026-10-31-background-work-reports-to-a-coordinator.md`: a chat confirms the
routine it set up, and nothing about the routine's runs comes back to it.

A routine the user asked for in a chat remembers that chat (`routines.chat_session_id`): a
routine Atlas proposed there and the user saved, or one Atlas scheduled from their chat run
(`routine_schedule`). When one of its runs finds something, Atlas says so in that chat as a reply
of its own: the card's heading, what happened, the user's next move and where the card is
(`store.routine_findings`). It says it once per run, when the run's card comes in front of the
user: a finished run with something to show, or a run that found something and prepared a card
for the user's yes. It waits while that chat's turn is still open (a run going, a question or a
yes waiting on the user, a card of it still on its way), since the reply becomes the chat's newest
turn and would otherwise take the user's answer from the turn waiting on it; it drops it if the
chat was deleted. The reply notifies (kind `news`, opening the chat) unless the run's card already
notifies for a yes, and an open chat reloads to show it (`message.posted`).

The card stays on Approvals exactly as before; the chat line is an addition, not a second card.
A quiet run (nothing found) says nothing, a stuck run's card speaks for itself, and a routine made
anywhere else (the Routines page, an Open item's check, a round) keeps to its card.

This amends `2026-10-11-routine-executions-have-cards-on-approvals.md`,
`2026-10-13-atlas-schedules-routines-from-any-work.md` ("Cards are the delivery destination
regardless of origin") and `2026-10-14-proactive-communication-belongs-to-the-owning-card.md`
("ordinary chat remains its own conversation") for routines asked for in a chat: the user who
said "tell me when Kofi replies" looks for the answer where they asked (live 2026-10-24, rung
4.2: Atlas saw Kofi's reply within minutes but said nothing in that chat). It also amends the
Notification glossary entry: a finding told in its chat notifies, though it waits on nothing.

## Considered options

- **Keep results on Approvals and say so at set-up.** Rejected: honest, but not where the user
  looks for the answer they asked for.
- **A notification only, no chat line.** Rejected: it reaches the user but loses the context of
  the ask, and the chat's next turn wouldn't know Kofi replied.
- **Move the card into the chat.** Rejected: a routine's card carries its prepared work,
  decisions and discussion on Approvals; the chat line points to it instead.
- **Tell only routines marked as watches.** Rejected: there is no such mark, and a reminder or a
  report asked for in a chat is just as much an answer the user expects there.
