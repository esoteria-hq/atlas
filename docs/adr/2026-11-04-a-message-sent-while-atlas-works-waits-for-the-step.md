# A message sent while Atlas works waits for the step

Status: accepted (2026-11-04). Amended by
`docs/adr/2026-11-07-a-message-sent-to-a-stuck-model-call-cuts-it-short.md`: a model call stuck
without a word from the model is cut short for the message.

A message the user sends while a run works (a correction) waits for the step going, a model call,
a compression or a tool, to finish, then reaches the model as a plain user message before its next
call, as Grok Bot's steer inbox delivers one at the next step boundary (host bundle ce1748b,
`SandSteerInbox`). Nothing is cut short for it: the model call in flight finishes and is kept, and
a reply that would have ended the run goes on to read the message. Every submit answers
`steered`; `redirected`, Hermes's redirect, which cut the model call short, is no longer made, and
stays a stored and answered value for messages sent before. A stop still cuts the model call
short. The rest is as it was: the message is recorded as one of the task's directions, Auto
Review rechecks the task with it, and a card waiting on the user is cancelled by it.

Why: the user asked for Atlas to work as Grok Bot does. Grok Bot has code to cut a model call
short for a message (`IdleModelSamplePreempter`, only before the call writes anything) and to let
go of a slow read-only connector call (`raceMcpExecAgainstSteerRelease`), but ships both off:
its steer signal carries no preemption policy and `steerReleaseReadOnlyTools` is false.

## Considered options

- **Keep Hermes's redirect (cut the model call short).** Rejected at the user's choice: Atlas
  answers a correction a little sooner, but differs from Grok Bot.
- **Grok Bot's built-but-off preemption and tool release.** Not taken: Grok Bot doesn't ship them.
