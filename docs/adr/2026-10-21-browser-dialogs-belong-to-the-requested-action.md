# Browser dialogs belong to the requested action

Browser-use currently accepts every JavaScript confirm automatically, which can add an effect
that Atlas did not check when it acted. Atlas will handle a confirmation automatically when it
clearly belongs to the user's requested action and ask only when the dialog introduces a genuinely
new decision; a confirmation is neither fresh authority nor an automatic reason to ask again.
Dialog handling and its outcome must preserve current task ownership, scope checks, privacy,
Take over/Hand back and uncertainty behavior.

The user accepted this decision on 2026-10-21 during the browser-use comparison.
The driver replaces the pinned SDK popup handler on its own session before tab events. A
confirmation or before-unload produces a bounded pending observation with an opaque one-use ID.
The in-flight SDK action is cancelled and drained without dismissing the dialog or repeating its
input. Page reads report that pending state; further ordinary input refuses until it is resolved.
`browser_dialog` obtains exact dialog evidence and uses the existing task scope checker. An
ordinary requested save can proceed; a new decision uses existing question/review behavior.
The response keeps the account writer lock, execution/control fences and original action deadline.
A lost response is uncertain and enters reconciliation, never a response retry. An unconfirmed
still-open dialog remains a blocked unknown observation, so recovery cannot silently discard
its page as if it had crashed. Follow-up alerts/prompts are bounded and observed before the
page read, using a readiness barrier in an isolated world.

Chrome blocks normal DOM inspection while a JavaScript modal is open. Before checked input,
temporary native-function breakpoints pause alert/confirm/prompt immediately before the native
call. The existing isolated-world credential/frame/shadow audit then runs before Chrome opens
the modal. Only a successful audit under current ownership permits its bounded message to be
returned. Replaced functions and unverified calls withhold message text; before-unload uses a
fixed unsaved-work explanation. No page-script wrapper supplies a trusted privacy flag. The
protocol callback schedules work instead of awaiting a reply on Chrome's own message reader.
Call frames, arguments, prompt defaults and user-entered responses are never copied to history.

Alerts are dismissed and unsupported prompts cancelled, with observed outcome feedback. A
pending confirmation does not prove the original action succeeded: its resulting page must be
verified. Expired, stopped, superseded or privately held observations cannot be accepted. Take
over stops modal inspection; a human dismissal consumes the old observation, and only explicit
Hand back permits fresh automation. Cancellation-safe teardown drains owned work and releases
the debugger adapter. These are local controlled-Chrome and engine boundary results; live app
and designated EC2 acceptance remain part of the full improvement plan.

Native argument conversion can run page code after a pre-call audit. Only calls whose complete
native argument list contains primitives may release message text. Conditional native
breakpoints identify these calls; a separate unconditional debugger connection ensures every
other call withdraws any previous permit, including calls whose dialog Chrome suppresses.
Both observers end with the same cancellation-safe operation cleanup. No page-visible flag
or replaced window function grants privacy authority. Accepted before-unload waits for the
replacement document's loader and isolated world, rather than evaluating in the destroyed one.
