# Routine executions have cards on Approvals

Status: accepted; implemented.

Ordinary chat sessions cover unrelated work, so a routine is configured and accepted in chat or
on the Routines page, while each execution has one durable result/question card on the Approvals
page and is reachable from the routine's run list. This partially supersedes the session-only
presentation and page-retirement clauses in
`docs/adr/2026-10-10-the-reps-request-authorizes-execution.md` for routine executions; standing
authority and the retirement of mandatory per-action approval gates remain in force. Keeping
configuration acceptance, legacy approval records and execution cards distinct lets the rep
answer the intended task and receive finished work without turning every result into a request
for another yes.

Amended by [Routines save without a yes](2026-10-29-routines-save-without-a-yes.md): a routine is no longer accepted before it is saved. A clear ask saves at once and shows its Routine card in the conversation; only a routine run's change to its own routine still waits for the user's Apply, until runs manage routines themselves.
