# A message sent while Atlas works waits for the step

Status: accepted (2026-11-04). Amended by
`docs/adr/2026-11-07-a-message-sent-to-a-stuck-model-call-cuts-it-short.md`: a model call stuck
without a word from the model is cut short for the message.

A message the user sends while a run works (a correction) waits for the step going, a model call,
a compression or a tool, to finish, then reaches the model as a plain user message before its next
call. Nothing is cut short for it: the model call in flight finishes and is kept, and
a reply that would have ended the run goes on to read the message. Every submit answers
`steered`; `redirected`, Hermes's redirect, which cut the model call short, is no longer made, and
stays a stored and answered value for messages sent before. A stop still cuts the model call
short. The rest is as it was: the message is recorded as one of the task's directions, Auto
Review rechecks the task with it, and a card waiting on the user is cancelled by it.

Why: the user chose it. Waiting for the step means no model call is thrown away and made again,
and a reply that would have ended the run still reads the correction, so the message is never lost.

## Considered options

- **Keep Hermes's redirect (cut the model call short).** Rejected at the user's choice: Atlas
  answers a correction a little sooner, but the call it was making is thrown away.
- **Cutting a model call short only before it writes anything, and letting go of a slow read-only
  connector call.** Not taken at the time; the amendment above later cuts short a model call stuck
  without a word from the model.
