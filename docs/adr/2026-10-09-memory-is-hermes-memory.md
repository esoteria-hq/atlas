# Atlas's memory is Hermes's memory

Partly superseded by `2026-10-30-memory-follows-muses-files.md`: USER.md and MEMORY.md are now
Muse's sectioned files, 4,000 characters each, one fact per line; the memory tool, its lock and
scans, and `SOUL.md` stay as below.

The original decision below is retained for its rationale. The USER.md cap and frozen-memory
freshness are superseded by `2026-10-12-memory-preferences-reach-ongoing-work.md`: USER.md is now
4,000 characters, MEMORY.md remains 2,200, and ongoing calls receive current-memory deltas.

Atlas copies Hermes's built-in memory as it is: `SOUL.md` is written into the profile once and
never overwritten; `USER.md` (the rep) and `MEMORY.md` (the rep's world) change only through the
`memory` tool, with Hermes's character caps and injection scan; both are read when a session
starts and stay frozen for it; anything older is found with `session_search`. We dropped the
architecture page's `COMPANY.md` and `RULES.md`: company facts are `MEMORY.md` entries, and hard
limits belong in code at the approval gate, where a prompt line cannot be missed.

## Consequences

- A change to the shipped `SOUL.md` reaches new profiles only; an existing profile's copy is edited
  in place.
- There is no undo log or approval step for memory writes: a wrong entry is fixed by asking Atlas,
  which rewrites or removes it with the same tool.
