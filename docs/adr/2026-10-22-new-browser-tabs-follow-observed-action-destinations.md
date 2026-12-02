# New browser tabs follow observed action destinations

Status: accepted.

A successful click may open another task-owned tab while Atlas keeps reading the old page.
Blindly choosing the first new popup can select an advertisement. Opener identity and Chrome's
user-gesture flag alone do not establish the clicked control's intended destination.

One DOM click observes existing targets and source-window opening events on a short-lived CDP
connection. This preserves browser-use's single-handler event registrations. The clicked link's
URL, or one explicit literal window.open URL in its onclick attribute, identifies a destination.
That attribute is read as evidence; no JavaScript is evaluated to discover a destination. New
matching targets with the original opener can be followed. A unique observed initial destination
also identifies a redirected child. Unknown computed destinations and competing candidates are
returned for inspection through normal tab tools. They are never guessed from appearance order.
None of this evidence grants action authority; the normal requested-action check still applies.

The target-readiness observation lasts at most 400 ms after driver dispatch, inside the original
action deadline. New window targets are explicitly resumed before inspection: controlled Chrome
showed a delayed popup could otherwise leave its opener's formatting inspection blocked. Target
resumption and selection check the original task/control generation; Stop does not permit a
late switch. The observer connection is closed even on cancellation, with no click replay.

Feedback contains at most ten new tab summaries with bounded URLs/titles and an explicit notice
for ambiguous or omitted targets. Parked pages remain excluded. Existing tab list/switch/close
and explicit new-tab navigation stay available. Later openings beyond the bounded action window
require a fresh tab inspection; they do not acquire causal attribution retrospectively. Visual
click integration is part of the remaining richer-pixel-input work.
