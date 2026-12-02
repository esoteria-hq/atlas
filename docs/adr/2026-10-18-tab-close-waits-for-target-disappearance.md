# Tab close waits for Chrome target disappearance

Chrome can acknowledge `Target.closeTarget` while that target remains in `Target.getTargets`.
The driver also suppresses close errors. Returning the tab list immediately after its close
event can therefore report successful closure while the requested tab remains open; this was
reproduced by hosted real-Chrome CI.

After dispatching one close event, the readiness adapter observes the root target list until
that exact target disappears. It uses only the remaining configured action deadline, measured
before tab resolution and parked-page focus protection. If disappearance is not confirmed,
return PageStuck and ask the caller to observe the tabs again. Never retry the close action or
pretend the tab is absent by filtering it out. The existing parked-page guard still selects a
fresh safe tab before closing a focused tab when a held draft exists.

This adds a bounded postcondition check without changing the SDK’s focus/cleanup handlers or
its import boundary. Deterministic real-Chrome regressions acknowledge one delayed close and
one that never finishes: the first returns the actual remaining tabs; the second refuses after
the deadline while leaving the still-open tab observable. Both require exactly one close call.
