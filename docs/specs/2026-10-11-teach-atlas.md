# Teach Atlas from a cloud-computer demonstration

**Status:** replaced on 2 Nov 2026 by `.scratch/teach-like-grok-bot/spec.md` (Grok Bot's teaching: video capture, learning in the chat, no review window) and `docs/adr/2026-11-02-teaching-records-the-screen-as-grok-bot-does.md`. Kept as history.

## Problem Statement
A user knows a recurring workflow but cannot easily explain every screen and decision. Atlas can save/use skills but cannot learn one from a human demonstration.

## Solution
Choose Teach Atlas beside Take over in the cloud-computer header, describe the intended result in its dialog, Start teaching, demonstrate without microphone recording, then Finish. Review and edit the draft and its screenshots, then Save or Cancel. The ordinary Screen has no teaching form below it. Starting closes the dialog; the header shows a recording timer and opens Finish/Cancel controls. Record at most ten minutes, with a timer and warning. Test separately on supplied inputs before scheduling. Saved skills work across Atlas.

## User Stories
1. As a user, I want cloud-computer teaching, so that Atlas learns where it works.
2. As a user, I want to state the intended result, so that the demonstration has a purpose.
3. As a user, I want Start teaching to give me control, so that I can demonstrate.
4. As a user, I want a visible timer and recording indicator, so that I know when Atlas observes.
5. As a user, I want a ten-minute limit and warning, so that capture stays bounded.
6. As a user, I want Finish to create a draft, so that recording does not install a skill.
7. As a user, I want Cancel to delete the recording, so that an abandoned demo creates nothing.
8. As a user, I want no microphone recording, so that capture stays silent.
9. As a user, I want private sign-in to stop observation, so that credentials remain private.
10. As a user, I want automation excluded during teaching, so that Atlas does not interfere.
11. As a user, I want inputs, steps, decision rules and outcome checks, so that the skill is reusable.
12. As a user, I want example customers/dates generalized, so that Atlas handles new inputs.
13. As a user, I want missing or interrupted steps called out, so that Atlas does not invent them.
14. As a user, I want direct tools preferred where suitable, so that later runs are efficient.
15. As a user, I want editable instructions, so that I can correct the draft.
16. As a user, I want to inspect/select screenshots, so that I control retained evidence.
17. As a user, I want the existing skill library used, so that all Atlas tasks can discover it.
18. As a user, I want raw evidence deleted after Save/Cancel, so that only reviewed material remains.
19. As a user, I want cleanup failures shown and retried, so that deletion claims are honest.
20. As a user, I want matching skills proposed as updates, so that I avoid duplicates.
21. As a user, I want existing instructions shown and Update/Save as new, so that nothing is silently overwritten.
22. As a user, I want stale updates refused and supporting assets preserved, so that changes are not lost.
23. As a user, I want explicit Test skill with fresh inputs, so that saving does not repeat actions.
24. As a user, I want actual test progress/outcome tied to the saved version, so that edited skills are not credited with an old test.
25. As a user, I want reconnect/restart recovery to explain partial recordings, so that observation never silently resumes.
26. As a user, I want drafts available from Skills, so that I can leave the original Screen.

## Implementation Decisions
- Reuse authenticated RPC, task-owned Screen, guarded capture, versioned skill installer and normal task executor. No second skills system or foundation-model training.
- Explicit teaching observation differs from private Take over. Human input excludes automation; Finish/Cancel never implicitly Hand back.
- Private silent bounded video plus timestamped guarded screenshot selection/input activity; no raw keys or clipboard. Browser/native guards check before/after pixels. Protection stops capture; later recording requires a fresh explicit start after private login and Hand back.
- Ten minutes is wall-clock time. Stop, disconnect, deletion, superseding execution and service restart terminate observation without auto-resume. Partial evidence yields an explicitly incomplete draft.
- Bounded asynchronous generation consumes observed evidence as untrusted data. Only the user's goal/reviewed edits are instructions. Account as existing vision usage; generation has no action tools and cannot install/execute anything.
- Persist demonstration identity/ownership, state, draft, update version and test task. Idempotent starts; cancellation fences generation and retries.
- Initial generated packages contain instructions/reference evidence; no executable helpers run while drafting.
- Save selected evidence/instructions with the atomic personal installer. Updates preserve unmodified members, require the inspected version and show existing instructions. Save as new uses an unused name.
- Test creates a visible normal chat task only on an explicit press with inputs and a mode the
  user picks (`TeachingTestParams.mode`): a dry run (the default in the app) does the reading and
  preparation and reports what it would send, change or publish outside Atlas, and its limit is
  in the user's own request; a live run is real work with the usual permissions and cards. The
  run's instructions name the skill's id, version and mode and ask for a check-by-check report. Display real executor outcome, not a guarantee of future correctness. Package changes invalidate old test status.
- Raw cleanup is retryable and honest; retained reviewed skill evidence is separate.

## Testing Decisions
Use existing public seams: authenticated engine RPC with scripted model/cloud transport; cloud HTTP/Screen with real Chrome and Linux graphical conformance; real desktop window with typed fake engine. Test guards, idempotency, edited saving, stale updates, cancellation, cleanup retry, restarts and explicit test admission. Tests observe behavior, not internal class shapes. Run scripts/check after rebase and independent Standards/Spec review.

## Out of Scope
Local desktop capture, uploaded videos, voice, automatic scheduling, team sharing, model training, blind pixel replay and automatic generated-helper execution.

## Further Notes
Grok's documented product flow is the reference, not an available implementation. Claude has a similar review flow; Hermes provides learning/persistence patterns. Code is original Atlas work. All eight grill choices are agreed.
