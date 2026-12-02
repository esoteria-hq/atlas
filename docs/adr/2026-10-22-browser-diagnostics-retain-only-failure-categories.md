# Browser diagnostics retain only failure categories

The driver needs evidence that a website failed without exposing its private transport or
console contents. Each task's Diagnostics owns a separate Chrome protocol connection attached
to its current tab. It never replaces the browser-use loading listeners or enables HAR.

Only HTTP failure status/resource type, network failure resource type, console severity and
whitelisted native exception class are retained. Messages, arguments, descriptions, request IDs,
URLs (including paths), headers, bodies and stack traces are discarded, so privacy does not rely
on finding a secret inside arbitrary console text. An opaque attachment source identifies the
current observation. This deliberately sacrifices endpoint/message detail for bounded useful
website-failure evidence. It does not establish that the driver failed or the task succeeded.

Retention caps at 200 events and 50 aggregate groups, counting omissions. Runtime's replayed
pre-attachment events are discarded. Observation covers only the current attached tab, not prior
history, other tabs, workers or response contents. Missing observation returns a fixed limitation;
ordinary page work continues. Reads never reload a page or repeat a website action.

Synchronous callbacks check execution/control ownership and the current driver/tab binding.
A bounded monitor closes the socket after ownership or connection loss; explicit private control
and shutdown drain it. Reattachment starts fresh. Browser cleanup fences before closing Chrome
and joins dependent observers through cancellation. No private metadata is persisted to disk.

Diagnostic protocol messages are capped at 64 KiB before JSON/event parsing. Oversized events
make observation unavailable while the independent browser driver continues. DEBUG protocol
logging is covered by the actual console privacy sentinel regression.
