# Inspect public frames without releasing private control

The blanket closed-shadow restriction below is superseded by
`2026-10-20-inspect-closed-widgets-without-exposing-values.md`; the frame and private-control
requirements still apply.

Official public pricing pages embed cross-origin chat and analytics frames. Treating every
cross-origin frame as filled credentials incorrectly asks the rep to sign in. Inspect every
frame through an isolated Chrome world, using DOM frame identities to include out-of-process
frames that the page frame tree omits. Only a boolean protection result leaves this check.
Uncheckable frames, filled credentials, closed shadow roots and document changes still refuse
capture; bounded retries can establish a stable document. This costs extra Chrome calls before
capture. Teaching and pixel input keep their stricter restrictions, and cross-origin payment
entry remains unsupported.

Loading widgets can transiently replace a frame or its Chrome execution context while the
inspection is in flight. Retry a failed inspection from the beginning, at most four times with
0.5/1/1.5-second backoff; never release content from a partial inspection. Known filled sensitive
fields and known uncheckable surfaces refuse immediately. Persistent failures still refuse and
fixed, value-free explanations distinguish an inspection failure from private-input protection.
This adds a bounded wait to loading pages instead of sending Atlas into alternate-source loops.
DOM results, ordinary pictures and action evidence are checked again after capture and before
returning, so a widget that gains sensitive input during capture is refused as well.
An incomplete frame is retried rather than certified as empty. Remote iframe targets are
attached explicitly before inspection: Chrome execution-context IDs are target-local, and
creating a world through a parent session does not establish the correct evaluation session.
Keep the `complete` readiness requirement: admitting `interactive` documents let an initial
cross-origin payment-frame case return before the protected frame finished loading in a real
Chrome regression. Fixed allowlisted loading/frame-change/missing-document messages distinguish
refusal causes without exposing arbitrary exception text or implying sign-in is necessary.

A fresh authenticated message may redirect a task waiting for sign-in. It does not call Hand
back, release the human hold or grant browser/desktop access. The service continues enforcing
private control independently of task admission. Explicit Continue alone still cannot bypass
sign-in, and resource or uncertain-action recovery waits keep their existing controls.
