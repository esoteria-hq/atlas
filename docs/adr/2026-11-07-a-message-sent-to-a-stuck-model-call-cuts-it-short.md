# A message sent to a stuck model call cuts it short

Status: accepted (2026-11-07). Amends
`docs/adr/2026-11-04-a-message-sent-while-atlas-works-waits-for-the-step.md`.

A message the user sends while a run works still waits for the step going, with one exception: a
model call that has gone `control.STUCK_SECONDS` (30) without an event from the model is cut short
for it, at once or once it has been silent that long, and the run's next call reads the message.
Its submit answers `redirected`. A keep-alive line is not an event: DeepSeek sends them while a
request waits for the model, so a call answered only by them hasn't begun. A model thinking
quietly (an API that keeps its reasoning to itself, while its reasoning item is open) is never
stuck. Words the cut call had shown are kept as a stop keeps them, and calls it had made are
answered as not run ("Not run: you sent a correction."), the path Hermes's redirect used.

A message Atlas will never read (the run was stopped, ended or is restarting first) stays in the
chat with why, and its words go back into the chat's message box when the box is empty, never over
what the user has typed since. Reopening a chat, or reconnecting, keeps such a message: the run's
snapshot (`session.resume`'s `inflight`) holds only what the engine stored.

Why: on 2026-11-07 a chat's model call hung on DeepSeek for 293.7 s, answered by keep-alive lines
only, while "Waiting for Atlas to read this message." showed under the user's follow-up; the user
stopped it, and the follow-up was gone. Grok Bot ends a step stuck on an unresponsive model for a
new message: "Stop or a new message ends a Bot that's stuck on an unresponsive step within about 30
seconds" (Grok Bot study, `changelog/trace-D.md` D02, changelog v0.68.1). The 2026-11-04 decision
followed Grok Bot in not cutting a call short for a message; its preemption of a working call is
built but off. Cutting only a stuck call keeps to that: a call still answering, or thinking, finishes
and is kept. A refused send's draft comes back in Grok Bot too, without overwriting the current one
(`t.drafts.recoverDraft(e.slotKey, e.draft, {preserveCurrent: true})`, Grok Bot desktop 0.75.8
`dist/renderer/assets/index.eager-app-BPR02W4s.js`).

## Considered options

- **Cut any call short for a message (Hermes's redirect).** Rejected, as on 2026-11-04: Grok Bot
  ships it off, and a working call cut short is paid for again.
- **Leave stuck calls to the silence limits alone.** Not enough: the limits (minutes) are for a
  call nobody is waiting on; a user waiting with a new message gets Grok Bot's ~30 s.
- **Put a refused message's words back over what the user typed since.** Rejected: Grok Bot keeps
  the current draft (`preserveCurrent`); the message stays in the chat to copy from.
