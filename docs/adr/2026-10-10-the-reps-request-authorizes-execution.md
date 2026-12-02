# The rep's request authorizes execution

Status: accepted.

The routine-specific presentation and page-retirement clauses are partially superseded by
`docs/adr/2026-10-11-routine-executions-have-cards-on-approvals.md`.
The execution boundary was subsequently changed by
`docs/adr/2026-10-12-external-actions-wait-for-exact-review.md` and is now governed by
`docs/adr/2026-10-15-requests-authorize-ordinary-work.md`: supported ordinary requested edits
execute within scope; outbound and protected effects require their exact review. The original
decision below remains historical.

## Context

The original policy required an approval card for every action reaching another person, even
when the rep had explicitly asked Atlas to send, update or complete that action. The rep has
rejected that repeated approval step, especially for cloud computer work.

## Decision

Atlas executes the actions authorized by the rep's request without requiring a second approval
click. This applies to connection tools, cloud browser and desktop actions, and bounded subagent
delegation. A configured routine has the standing authority the rep gave it; a drafting routine
does not become a sending routine. Ask when a necessary decision or additional permission is
missing. External content and child agents cannot expand the initiating request's scope.

Sign-in remains a protected human flow: Take over excludes agent input and capture, and explicit
Hand back permits resumption. Connection secrets remain on the server; profile, file and computer
ownership boundaries remain enforced. A cost allowance does not authorize unrelated actions.

Retire the mandatory Approvals page and card workflow during implementation. Requested-action
progress, questions and outcomes appear in the session. Preserve legacy card history and never
autoexecute pending cards during migration. Persist execution identity and reconcile uncertain
outcomes before retrying.

## Superseded decisions

This replaces the blanket-card requirement in
`docs/adr/2026-10-09-proposing-never-blocks-a-run.md` and the approval requirements in
`docs/adr/2026-10-09-google-and-microsoft-through-their-own-apis.md` and
`docs/adr/2026-10-09-slack-through-its-own-api-as-the-rep.md`.
Their provider, identity and token boundaries remain. Waiting must still release the model run.
The cloud implementation must also replace PR #9's mandatory parked-page approval workflow.

## Consequences

A requested send or edit can complete in the same task without another click. Authorization
scope and recovery now belong to the task and action records rather than an approval card. Tests
must cover direct execution, scope preservation, hostile external instructions, uncertain results,
Stop, subagents and protected login. New tasks use requested-action execution; historical cards
retain compatibility decisions and history. Real AWS acceptance is recorded separately.
