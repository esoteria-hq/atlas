# Proposing an outbound action never blocks a run

The blanket approval-card requirement is superseded by
`docs/adr/2026-10-10-the-reps-request-authorizes-execution.md`.
In a chat, it is replaced by `docs/adr/2026-10-30-chat-cards-follow-grok-bots-card-workflow.md`:
a chat card holds Atlas's turn as Grok Bot's does, and the user's click wakes Atlas.
The text below records the original decision and currently implemented workflow.

A tool that wants something to reach another person creates an approval card and returns at
once, telling the model the action is proposed and not sent; the run carries on and ends as
usual. When the rep approves, edits or dismisses the card, `atlas/approvals` executes or drops the
action without calling the model and writes the outcome into the session that proposed it, where
the model reads it on that session's next run. Hermes instead holds a run open on its approval
prompts until the user answers. That suits a rep sitting in chat, but a job runs with nobody
present, and one mechanism has to serve chat, Compose and jobs. The cost: in chat, Atlas cannot
confirm "sent" in the same reply; it learns the outcome on the rep's next message.

2026-10-25: chat had drifted from this. A chat turn that left a card ended waiting on it, and the
card settling ran the model again in that chat, so one approval re-opened a finished turn for
minutes and the user's next message became a correction to it. Now a chat or Compose turn whose
reply reached the user ends completed with its cards still waiting, as above. Two kinds of work
still wait on their cards and carry on after them: a Sales quote, whose Pay and start means "start
the paid work", and background work (routines, briefs, rounds, wake-ups, Subagents), which nobody
reads as it ends and whose next step depends on what the user decided.
