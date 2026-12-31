# New tabs, dialogs, regions and diagnostics

The observers beside the driver: new tabs, native dialogs and modal privacy (with `browser_operations.py` and `async_cleanup.py`), semantic regions, and diagnostics and their cap. Moved from `cloud_computer/AGENTS.md`.

`browser_new_tabs.py` observes DOM-click openings on a separate short-lived CDP connection,
keeping SDK handlers intact. It compares new targets/opener identity with the clicked link or
single explicit literal window.open destination. Matching targets become the working page;
unknown or competing targets are bounded metadata for inspection, never a first-popup guess.
It looks once the opener has settled after the click and returns at once when nothing opened.
Readiness stays within the action deadline and task/control fences are checked before resuming
or switching targets. Parked targets are excluded. See
`docs/adr/2026-10-22-new-browser-tabs-follow-observed-action-destinations.md` and
`docs/adr/2026-11-15-browser-actions-wait-for-a-quiet-page.md`.

`browser_settle.py` waits, after every action and before its page read, until the page in front
is quiet: parsed, no change for 80 ms since the input, and no fresh request (pictures, fonts and
streams aside) or download of the
action in flight; at most 0.8 s past the input or a new document's parse, 3 s while one is on its way, and at
most half the
operation's remaining budget. Its probe runs in its own isolated world (`atlas-page-probe`), so
the page's scripts never see it, and counts DOM changes (a same-value attribute write and
repeated style writes aside), field input and scrolling in the page and its same-site frames.
The probe before the action and the one settling ended on give the Page's `change`: navigated,
changed, none, or loading while a new top document was still on its way. Settling never fails
the action; it runs inside the dialog race, so a dialog opening meanwhile is the action's.

`browser_dialogs.py` owns bounded native-dialog observations and one-use checked responses;
`modal_privacy.py` audits native alert/confirm/prompt calls through temporary Chrome breakpoints
before a modal blocks normal inspection. A separate unconditional debugger observes every call;
only primitive-argument conditional hits permit text after the full credential audit. Coercing
arguments withdraw permits without exposing values. Both connections close with the operation.
It uses the existing full credential audit, never a
page-authored privacy flag. Unverified text is withheld, before-unload has a fixed unsaved-work
explanation, alerts are dismissed and unsupported prompts cancelled without their defaults.
Confirmations wait for the engine's exact requested-action check. Pending dialogs block further
page input, keep the original task/control identity and action deadline, and never cause an
opening click to be replayed. Human responses are not attributed to Atlas. Take over ends modal
inspection without responding; only explicit Hand back releases the private hold.
`browser_operations.py` coordinates protected pre-action observation, dialog interruption and
fresh outcome reading within the existing operation deadline. Its privacy check before input
reads the page in front; opening a web address, going back or forward in history, or switching
tabs doesn't act on that page, so only the page it lands on is checked, while refreshing and
`javascript:` addresses act on the page in front and are checked first like any input.
`async_cleanup.py` drains owned
teardown through repeated cancellation; `browser_startup.py` re-exports it for existing drivers.

`browser_regions.py` owns task/control/tab/document/node-bound semantic discovery and reads.
`browser_region_tree.py` filters the existing SDK serialized rich DOM without renumbering its
selectors; frame/open-root facts and native text formatting remain available. Isolated native
source checks use the containing HTML frame, not an iframe element's child frame ID. Original
node/document replacement refuses, as do pending dialogs. Discovery and read limits expose
omissions; content revisions fence character continuations. Current catalog scopes survive the
100-binding retention cap. These read-only endpoints optimize output, while retaining the full
protected DOM capture and existing full/Markdown/search/find paths.

`browser_diagnostics.py` owns a separate current-tab CDP observer, preserving SDK loading
listeners and disabled HAR. It retains only bounded classified counters (200 events/50 groups):
HTTP status/resource type, network failure type, console severity and whitelisted exception
class. No URLs, headers/bodies, request IDs, console arguments/messages or stacks survive.
Settling reads each tab's requests in flight (a session/request ID pair and start time each, held
only until the request ends or its session detaches) directly from `ReadySession`'s main Chrome
CDP connection via `TabTraffic` in `browser_settle.py`, so unavailable or disconnected
diagnostics never weaken settling.
Replayed Runtime history is discarded. Composite execution/control and source bindings fence
callbacks; a monitor closes lost/stale sockets, and private control/Browser teardown drain
observation. A disconnected or reset driver invalidates ownership before its CDP client is read;
attachment then drains old observation without requiring a live driver transport.
Connection failure returns availability/coverage limitations without breaking page
work. `/browser/diagnostics` validates a strict ordinary identity before allocation and never
reloads or replays website input.

Diagnostic protocol messages are capped at 64 KiB before JSON/event parsing. Oversized events
make observation unavailable while the independent browser driver continues. DEBUG protocol
logging is covered by the actual console privacy sentinel regression.
