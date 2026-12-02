# A chat send blocked for its message asks the user

Status: accepted (2026-11-03).

When Auto Review blocks an email, Slack message or text, its reviewer now says why
(`send_concern`): `not_asked`, when the only problem is that the user didn't ask for it to go, or
`the_message`, when the problem is what it says or exposes, or who gets it. In the user's own chat
turn, a `the_message` block makes no draft card: the call's result tells Atlas to say what was
blocked and why and ask the user what they want. Every other block keeps its draft card with the
reviewer's reason, as before: one nobody asked for, one in a background run (a routine, a round, a
brief, work an email woke) or a Subagent's, one the user's Ask first rule paused, a card the user
has already seen and said to send, and the same message blocked again in that chat.

Why: Grok Bot's blocked-send reminder has its model draft the card when the user only didn't ask,
and ask the user, with no card, when the message itself is the problem. In Atlas code makes the
draft card, so the model can't choose; the reviewer, which already decided why it blocked, names
the kind. Asking needs someone to answer, so only the user's own chat turn asks: a background
run's card is the only way its send reaches the user. A second block of the same message keeps
its card, so a user who said "send it as it is" is never left without a way to send it.

## Considered options

- **Keep the card for every block (as before).** Rejected: a message that leaks a private price
  or goes to the wrong person sits one click from going out, where Grok Bot asks first.
- **Let the model withdraw the card after reading the reason.** Rejected: a second step the model
  can skip, and the card has already been made by then.
- **Read the kind from the existing `blocked_effect`.** Rejected: an outbound block covers both a
  send nobody asked for and a send to someone the user never named.
