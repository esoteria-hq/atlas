# Only the user's own runs change memory; other work may only add to it

Superseded by `2026-10-30-who-may-change-memory.md`: work someone else's message started no
longer adds to memory at all; its saves wait in Heard, not yet kept, until the user keeps them.

A run that began on other people's text (a Wake-up on an incoming email or message, a check, a
round, a routine's run, news Atlas carries into a chat's work) may add a memory line but never
replace or remove one: the `memory` tool refuses `replace` and `remove`, alone or in a batch, as
Hermes's unattended background review does (`_background_delete_gate`, without its pending
store). Only work the user's own words started keeps full edit: their chat or Compose request and
their discussion of a card (`task_authority.started_by_the_user`, read from the root task, so a
Subagent works as its parent's run does). Every line still names the session whose run wrote it
in the memory log, so a planted line can be traced and forgotten on What Atlas knows.

One crafted email could otherwise rewrite or delete a standing fact the user gave ("Prefers:
drafts under 120 words") in every later prompt. It can still add a line, which the threat scan
checks and the user can see and forget; it can no longer take the user's own lines away. The cost
is that a contradicted fact found in the mail waits for the user's next chat to be replaced (the
background review already worked this way).

This keeps `2026-10-09-memory-is-hermes-memory.md` (no approval step, no pending queue) and
narrows what non-user runs may do with the same tool.

## Considered options

- **Hold background adds as pending, one tap to keep** (card D-46 option 1). Rejected: it amends
  the memory ADR with a queue the user must work through, and Hermes itself only stages deletes.
- **Keep full edit and scan harder** (Akash's position 04). Rejected alone: a well-written email
  talks round a pattern scan; the source log it asked for is kept.
- **Tell by trigger alone.** Rejected: the user's discussion of a card runs as a job, and Atlas's
  own news can start a run in a chat session.
