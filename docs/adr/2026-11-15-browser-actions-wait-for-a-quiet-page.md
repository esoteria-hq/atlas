# Browser actions wait for a quiet page, not fixed pauses

Status: accepted (2026-11-15).

Every browser action on the cloud computer used to end in fixed waits: browser-use's half-second
watch for a download to start after each click, the new-tab watch's 400 ms whenever nothing
opened, and a navigation's wait for the load event. Measured on real headless Chrome, those waits
were most of a click (1.4 to 1.6 s of 1.76 s) while the page was read 0.04 s after the input, so a
save that answered 300 ms later was read before it landed. A heavy site's load event may never
come, and the privacy check refused a page until it had.

Now one settling step follows every action and comes before the page read (`browser_settle.py`,
inside `browser_operations.perform`), adapted from browser-use 1.0.5's `settle()`. A probe in its
own isolated world, which the page's scripts cannot see, counts changes in the page and its
same-site frames. Settling ends once the document is parsed, nothing changed for 80 ms since the input, and the tab
has no request under 1.5 s old in flight, pictures, fonts and streams aside (from the driver's own
Chrome connection, independently of the diagnostics observer) and no download of this action still
arriving: at most 0.8 s past the input or a new document's parse, or 3 s while a new document is on
its way. It never fails the action, and it runs inside the operation's dialog race, so a dialog
opening meanwhile belongs to the action. The probe before and after gives the action's change line:
navigated, changed, none, or loading when a new page was still on its way.

What that replaces, and what it costs:

- The click's download-start wait is gone; the task's transfer observer sees the download, and
  settling waits for one that began during the action
  (`docs/adr/2026-10-22-task-download-observation-survives-action-requests.md`).
- The new-tab watch looks once the opener has settled and returns at once when nothing opened;
  its 400 ms remains only for a target that opened and is still blank
  (`docs/adr/2026-10-22-new-browser-tabs-follow-observed-action-destinations.md`).
- A navigation waits for its document to be parsed, then settles; the privacy check refuses a
  document still being parsed rather than one whose images or frames are still loading. Its two
  checks around each capture are unchanged.
- A page that opens a tab or starts a download on a timer, with no request and no change in
  between, is no longer caught once the page has been quiet 80 ms. The old window caught such a
  timer under about 0.9 s only because of the fixed waits; a later opening shows in the tab list
  and a later download in the download status, without causal attribution, as before.
