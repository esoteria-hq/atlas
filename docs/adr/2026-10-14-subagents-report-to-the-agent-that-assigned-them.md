# Subagents report to the agent that assigned them

Subagents work in the background while the rep keeps chatting, and a rep's message no longer
stops them. They never ask the rep questions, and they raise no approval card of their own, with
one exception added on 30 Oct 2026: when Auto Review blocks a Subagent's call that reaches nobody
(a CRM edit, a command), the Subagent retries the same call for its card, which reaches the user
directly, and Allow lets it carry on, as Grok Bot's helpers do
(`docs/adr/2026-10-30-subagents-come-in-grok-bots-types.md`). Sends, launches and spends still come
back as drafts. An action needing a card
comes back as an exact draft that the parent turns into its own cards. A question comes back to
the parent, which answers it or asks the rep once. Each Subagent batch returns as one new
message. A sign-in still reaches the rep, because only the rep can sign in. Stacked sales work
the rep explicitly requested still executes from a Subagent, but for its sends, launches and
spends (`docs/adr/2026-10-16-subagents-draft-and-atlas-sends.md`). Before this, every Subagent reached
the rep on its own, so parallel work arrived as a stream of cards and questions at unrelated
moments, and any message from the rep discarded the work in progress.

## Considered options

- **Subagents keep raising their own cards and questions (as deepagents surfaces a Subagent's
  approval straight to the person).** Rejected: background work would interrupt the rep at
  random moments, without the context of the request it serves.
- **Subagents may not seek approval at all, and the action is refused (Hermes's CLI, deepagents'
  experimental background Subagents).** Rejected as incomplete: the draft would be lost. Atlas
  keeps it and lets the parent present it.

## Consequences

The rep still decides every card, and the parent can only propose one. A card from delegated
work arrives later than before: when its batch finishes, not when its Subagent finishes. Urgent
work is assigned as its own batch to come back sooner. A batch that finishes while the parent
waits on the rep's cards or answer is reported once the rep has decided them, so the rep has one
thing in front of them at a time.
