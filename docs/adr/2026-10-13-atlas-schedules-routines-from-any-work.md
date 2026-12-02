# Atlas schedules routines from any work

Status: accepted; implemented.

Atlas can schedule routines while pursuing the rep's goal from any execution path, including
chat, Compose, another routine, an app event, background work or a delegated task. Routine is
the single user-facing concept for one-off checks, temporary monitoring and standing recurring
work; scheduled work retains its originating task and scope. A relevant continuing goal or
commitment justifies automatic scheduling without a separate configuration acceptance; a
standalone factual lookup normally receives an answer and suggestion instead. This changes
the configuration-acceptance requirement for Atlas-created routines in
`docs/adr/2026-10-11-routine-executions-have-cards-on-approvals.md` and the chat-only creation
flow in `docs/specs/2026-10-11-routine-chat-and-results.md`. Future work cannot expand the
initiating request's authority, as required by
`docs/adr/2026-10-10-the-reps-request-authorizes-execution.md`.

Atlas may choose and adjust check timing using evidence and the rep's preferences; explicit
times and deadlines take precedence. Reuse the existing scheduling and routine execution
infrastructure rather than introducing a separate execution system. Scheduled work surfaces
an execution card only when Atlas has something useful to tell the rep or needs their input;
starting or completing an occurrence alone does not surface a card.
Checks with nothing useful to report remain quiet in history. When a card is surfaced, that
occurrence's progress, questions, answers and result stay on the same card. A later occurrence
may surface its own card when warranted. Cards are the delivery destination regardless of
origin, because ordinary sessions cover different topics. Immediate answers and ordinary Q&A
remain on their current surface.

Automatically created routines have a completion condition or end date. They stop when their
goal is achieved, their deadline passes or the rep cancels them. Without a sensible monitoring
horizon, Atlas schedules one useful check first; explicitly requested monitoring until cancellation
may remain ongoing. Stopping a routine also stops its outstanding derived routines serving the
same goal, while successful completion of one execution preserves future work it scheduled.
Matching goal, subject, timing and scope reuse an existing routine and retain both origins;
distinct subjects or conflicting instructions are not silently merged.

Temporary failures retry quietly when there is still time to complete the work. A card surfaces
when the rep's help is needed, the work cannot complete or a deadline is at risk. An explicitly
requested reminder is useful delivery when its time arrives even without a source change.
Saved routines survive deletion of their originating chat and retain their purpose and necessary
context independently. Explicitly stopping an originating task stops its automatically created
future work serving the same goal; successful completion preserves it.

The rep confirmed the design by requesting the spec and implementation tickets.
Implementation plan: [spec](../../.scratch/atlas-self-scheduling/spec.md) and
[tickets](../../.scratch/atlas-self-scheduling/README.md). Implementation and acceptance evidence: [verification](../../.scratch/atlas-self-scheduling/verification.md).

Amended by [Routines save without a yes](2026-10-29-routines-save-without-a-yes.md): in the user's chat, Compose and a card's discussion Atlas schedules its own follow-ups with the `routine` tool and a goal (a one-off, or one with an end date or a "Finished when:" line), not `routine_schedule`; Atlas's own runs then got `routine` too, and `routine_schedule` went.
