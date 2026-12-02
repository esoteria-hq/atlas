# Teaching observes only explicit demonstrations

**Status:** replaced by `docs/adr/2026-11-02-teaching-records-the-screen-as-grok-bot-does.md`.

## Context
Private Take over excludes capture. Teaching needs human control and observation together. Reusing private takeover would weaken sign-in privacy.

## Decision
Use an explicit bounded demonstration observer on a task-owned display. Human control excludes automation. Guard pixels before/after capture, stop on protection/lifecycle changes, never retain raw keys/clipboard, and never automatically resume. Finish/Cancel leave control held until explicit safe Hand back. Review saves via the existing installer; skills grant no additional authority.

## Consequences
Teaching can observe demonstrations without weakening ordinary takeover. Interrupted recordings explicitly remain incomplete. Raw evidence is removed after Save/Cancel with cleanup failures visible. A separate recorder lifecycle is required.
