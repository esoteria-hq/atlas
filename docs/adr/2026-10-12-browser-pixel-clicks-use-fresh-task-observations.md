# Browser pixel clicks use fresh task observations

Atlas keeps browser pixel fallback inside the task's browser service, using browser-use only
as a driver, while native Chrome control remains excluded. A short-lived, one-use observation
binds unchanged screenshot and viewport state to execution/control epochs; scope checks use its
transient vision description plus live target/form evidence. Moving pages, frames and unsupported
zoom require reobservation or human handoff: this trades coverage for reliable coordinates and
preserves the credential, account-write and request-authority boundaries.


A crop is a read of the same original observation, with strict bounded integer x/y/width/height.
The service validates the whole original frame and execution/control identity before and after
cropping. It returns the original viewport dimensions plus the crop offset; the transient vision
prompt maps coordinates back to that original viewport. Crops neither extend the thirty-second
expiry nor consume the one-use input receipt. The trade-off is requiring another full observation
when a small detail changes, rather than silently treating a crop as fresh action authority.

Visual hover/right/double/modifier clicks use the same receipt and exact scope path. Evidence
includes the original Chrome backend node, mode and modifier set. Each rich press retains that
node and checks coverage, viewport/document and current authority; the second press cannot move
to a descendant created by the first. Rich pointer release drains through cancellation, with
modifiers carried as event flags rather than held keys. A partial sequence returns an uncertain
outcome for inspection. Plain coordinate clicks preserve SDK safety validation, and related new
tabs use the same source-window observer and checked-destination rule as numbered clicks.

Exact node identity alone does not preserve action scope: a first press can relabel that same
node as a different action. Every rich press also compares protected activation/form evidence.
For a child hit, evidence identifies its enclosing actionable control and causal tab capture
resolves its enclosing live anchor, without replacing the original hit identity.
