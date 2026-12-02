# Wait for target readiness before driver session lookup

Chrome can report a live attached page while its child `Target.setAutoAttach` acknowledgement
is still pending. The pinned browser-use driver publishes its session only after that response,
but its two-second lookup reports an unpublished page as missing and new-tab navigation loses
focus. `browser_startup.py` owns a narrow BrowserSession adapter: wait for publication for at
most thirty seconds, checking Chrome still owns the target, then delegate unchanged session
and focus validation. Initial connection also keeps the SDK's fifteen-second startup cap.
No navigation, input or send is repeated, and child monitoring remains required. Parking uses
explicit fresh-tab creation and checked event results instead of navigation's fallback to the
current tab; an attachment timeout preserves the held page and its typed refusal. Startup owns the session before awaiting it so any failure still closes the driver
and Chrome. The enforced SDK boundary permits this readiness adapter beside `browser.py`;
other service modules remain independent of browser-use. This adds bounded connection latency
instead of patching the SDK globally, publishing unready sessions or retrying unknown actions.

The SDK also resumes a debugger unconditionally on every focused session lookup. That optional
command can exhaust the page deadline after Chrome already reported a navigation refusal,
turning a known refusal into an unknown timeout. The adapter uses the SDK's validated lookup
without that resume and applies the same page-only focus rule. Atlas launches and attaches its
own Chrome without debugger waiting; SessionManager already resumes any target whose attach
event actually says it is waiting. A transport regression holds the redundant command after a
real connection refusal and verifies the original reason survives the unchanged page deadline.
