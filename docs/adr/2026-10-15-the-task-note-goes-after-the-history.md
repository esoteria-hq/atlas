# The Task note goes after the history

Status: accepted; amended by `docs/adr/2026-10-17-task-evidence-is-separated-from-developer-authority.md`
and `docs/adr/2026-10-22-the-conversation-is-written-once.md` (the note is written into the
conversation once, never rebuilt after the history). Amends `docs/adr/2026-10-12-memory-preferences-reach-ongoing-work.md`.

OpenAI caches a request only as far as it matches the start of the one before. Atlas appended the
fresh task state (rep directions, recorded steps, Subagent outcomes, To-do list, Notepad pages) and
memory changed since the session began to the end of `instructions`. That puts them ahead of the
history, so a change on every call left only the tools and frozen system prompt cacheable, and
every history token was re-sent at full price. We now send all of it as one Task note: a
`developer` message at the very end of the input, rebuilt on every call and never stored.
`instructions` is the session's frozen system prompt, byte for byte, on every call. The Task note
holds short lines and pointers to saved results, never whole tool outputs, which the history
already carries. This is how Hermes keeps its cache (`hermes_cli/goals.py`: the continuation is a
message appended after the history; `agent/turn_context.py`: per-turn context rides the user turn,
"so the system prompt stays byte-stable").

## Considered Options

- Keep the task state in `instructions`, but slimmed: rejected. Any change still uncaches the whole
  history, and it changes on every tool call.
- Send it as a `user` message, as Hermes does: rejected. The model could then read Atlas's own
  bookkeeping, including the rep's directions it restates, as the rep speaking anew. A `developer`
  message is the app's voice.
- Drop the Task note and rely on the summary: rejected. A sales agent must never lose the rep's
  exact directions or which sends already happened, and the database states those exactly.
