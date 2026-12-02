# A silent turn is reminded to send, as Grok Bot does

Amends [Atlas talks only through SendToUser](2026-11-02-atlas-talks-only-through-send-to-user.md).

In a chat turn the user opened, Atlas reminds the model in code to send, with Grok Bot's two silence
reminders (its `start-of-turn-ack-reminder-middleware.ts` and `send-message-reminder-middleware.ts`,
host bundle ce1748b). Both use the same triggers, thresholds and wording, with Atlas's tool names
(`atlas/harness/silence_reminders.py`).

- **Start-of-turn acknowledgement.** The turn has made more than one tool call and has had no text
  `SendToUser` and no reaction. The reminder says to acknowledge the user right now with a one-line
  `SendToUser`.
- **Silence.** More than six tool calls have gone by since the last `SendToUser`. The reminder says
  to send one brief update in a complete sentence, with no play-by-play. When the run can start a
  Subagent, it also says to delegate nontrivial work instead. It says to leave `end_turn` off and
  to send the final answer in its own `SendToUser` with `end_turn: true`.

A reminder is written once, as engine news on the newest tool result, where Atlas's other mid-run
news goes (`docs/adr/2026-10-22-the-conversation-is-written-once.md`). It is not the user-role
`<system_reminder>` message Grok Bot appends, so every later call still extends the same prefix.
Counting starts again from each reminder, as Grok Bot's injected message restarts it, and from
each send. An acknowledgement reminder the model ignores comes again after two more calls.

The reminders cover the same turns as Grok Bot's. They don't run for:

- a Subagent: it has no `SendToUser`;
- a run nobody watches (routines, checks, briefs, the Coordinator): Grok Bot's automation runs;
- a hidden wake, or a turn that resumes after a turn-ending send or a final reply, such as a
  Subagent's report coming back: Grok Bot's silence-allowed revivals;
- Atlas's own words opening a chat;
- a compaction's summary.

Compose, Atlas's voice surface, has no `SendToUser`, so Grok Bot's voice-call exemption has
nothing to cover here. Grok Bot's voice-memo clause and cursor-agent card are left out, because
Atlas has neither.

The unsent-answer fallback stays, as the last resort. Words a run ends on after a step that sent
nothing are still sent for it and marked `unsent_answer`. The reminders exist to make that mark
rare: in the 2026-11-04 check, nine chat runs ended on plain text, and one Compose-routed chat
never acknowledged (`.scratch/verification-2026-11-03/phase-d/subagents.md`, B7).

## Considered options

- **Only the prompt, as before.** Rejected. "How a turn works" already carries Grok Bot's line
  word for word, and DeepSeek still went silent. Grok Bot backs the same line with these
  reminders.
- **A user-role reminder message, as Grok Bot sends it.** Rejected. Atlas writes engine news into
  a tool result instead, so the conversation is written once and its prefix stays cached.
- **Reminding hidden wakes too.** Rejected. Grok Bot lets a revival stay quiet, and the fallback
  still delivers an answer one of them forgets to send.
