# A chat message sent while Atlas works redirects an in-flight model call

Status: accepted (2026-12-09). Amends
`docs/adr/2026-11-04-a-message-sent-while-atlas-works-waits-for-the-step.md` and
`docs/adr/2026-11-07-a-message-sent-to-a-stuck-model-call-cuts-it-short.md`.

When the user sends a message in a chat while its run has a model call in flight, Atlas cuts that
model call short at once (`redirect=True`, answering `redirected`), retracts any half-streamed
`SendToUser` bubble, stores the user's message, and starts the next model call with it immediately.
When a tool batch is running, that running batch finishes so side effects stay consistent, and any
unstarted tool batches queued after it from the same model reply are skipped as
`"Not run: you sent a correction."` before the next model call reads the message (`steered`). A
compression in flight still finishes (`steered`). Background subagents steered via `Agent.steer`
keep `redirect=False` and wait for their current step (or `STUCK_SECONDS` when silent).

Why: waiting for a slow or long reasoning model call (and every queued tool batch after it) left
follow-up messages sitting unread for 5 to 30 seconds while Atlas finished work the user was
already redirecting. Cutting the in-flight model call and unstarted tool batches makes chat
follow-ups take effect within milliseconds while preserving the save-then-act invariant on running
tools.
