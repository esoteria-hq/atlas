# The browser driver

The driver's folders and the private-network firewall, `browser.py` and the driver's parts, a task's Chrome (`browsers.py`: its pool, replacement, freezing and idle closing), `chrome.py`'s environment and caches, operation deadlines and recovery, and ReadySession's reconnect. Moved from `cloud_computer/AGENTS.md`.

Temporary driver configuration is separate per OS user. Root maintenance imports must not create
the HTTP guard's default driver folders with root ownership. The private-network firewall allows
established replies from service port 8790 to the configured server; it still rejects new private
connections from the browser/service UID.

- `browser.py` coordinates guarded actions and records driver ownership before startup.
  `browser_element_clicks.py` owns DOM pointer dispatch, verified controls and tab/download outcomes;
  it retains the same capture, scope, control and action deadline as visual inputs.
  Resource retrieval accepts an observed numbered link or, with `ref` omitted, the current
  non-HTML HTTP(S) document itself. Native document/node/loader evidence is checked again before and
  during the bounded GET. Opaque-origin raw documents use a credential-free client through the
  existing guarded browser proxy; native authenticated links/nonopaque documents keep their
  same-origin reader. Redirects and model-supplied URLs/headers remain refused.
  Optional `name` chooses only a bounded plain download filename, included in scope evidence;
  directory components refuse and existing duplicate destinations are preserved.
  `browser_reading.py` owns protected page reads, searches, dropdowns and PDF/picture exports;
  `browser_page_view.py` writes the page view a read and every action answer carry, from
  browser-use's captured tree and in the shape of browser-use 1.0's accessibility list: one
  line per numbered element (`[N] role "name" = "value"` with its states and hints, a wrapper
  holding only one control sharing its line; a password or payment field, or one a private fill
  typed in, shows `= "<redacted>"` while it holds anything and no value when empty), `## ` headings and the visible words between
  (a table's cells split by ` | `, and a `[3]` in them written `\[3]` so it never reads as a
  number), led on a page longer than the screen by a `Page:` line of how many screens of it are
  above and below (browser-use's `page_info`);
  `browser_references.py` numbers it by Atlas's references and marks `*` an element the last
  page view didn't show;
  `browser_images.py` draws full-page and numbered pictures; `browser_interactions.py` owns
  drag input, checking each endpoint is hit-testable through its document and shadow hosts
  before any pointer press; `browser_wait.py` owns finite condition polling on one document; `browser_session_state.py` reattaches before the private page check and freezes/thaws tabs; `browser_capture_checks.py` refuses a capture while a filled protected field shows; `browser_run_code.py` runs browser_run_code's script in `run_code/worker.mjs`, a Node process under the permission model, through an allow-list: the script's page, locators, keyboard and mouse are proxies made in its own vm context (a locator is its chain of factory calls, replayed on the real page), each click, Enter or Space is checked with `PRESSES`/`pressed_send` and refused when it would send, typing into a credential field is refused, in-page JavaScript and the other blocked calls answer policy_denied, and downloads are pointed back at the task's folder after it (`docs/adr/2026-11-02-browser-scripts-run-through-an-allow-list.md`);
  `browser_parking.py` owns held pages, including DOM/pixel/focused-key proposals;
  `browser_parked_send.py` checks and sends them. Direct and SDK-wrapped click timeouts
  return an uncertain outcome, consume the hold and retain the attempted page for inspection.
  These remain parts of the same driver.
  `browser_routes.py` registers browser HTTP endpoints; `guard.py` admits them by `routes.py`.
  Failed attachment still stops the recorded session and Chrome. Closing stops the session's
  event buses again once Chrome is closed: bubus
  restarts a stopped bus on any dispatch (a late Chrome event) and its loop swallows the cancel
  that ends `asyncio.run`, so a bus left running holds the service's shutdown forever. `browser_startup.py` waits up to thirty seconds for a live Chrome target's
  session to be published before the driver's fixed two-second lookup; Chrome child attachment
  can finish after that lookup's deadline. Initial connection keeps the SDK's fifteen-second
  startup cap. The adapter preserves session validation, page-only focus and child monitoring.
  Ordinary lookups omit the SDK's unconditional debugger-resume lookup. Newly opened window
  targets are explicitly resumed before inspection: a popup can otherwise block its opener's
  JavaScript while its initial document attaches. It
  fails on a closed target or exhausted deadline, and never retries page actions. Parking opens
  a fresh tab explicitly; a failed attachment keeps the held page intact and returns its refusal. See
  `docs/adr/2026-10-18-wait-for-browser-attachment.md`.
  Public tab close also confirms target disappearance through Chrome before returning the open
  tabs. Observation uses the close action’s remaining configured deadline; an unconfirmed close
  fails with PageStuck and asks for a fresh observation. It never repeats the close request, and
  the parked-page focus guard still runs first. See
  `docs/adr/2026-10-18-tab-close-waits-for-target-disappearance.md`.

- `browsers.py` selects a task's independent Chrome/profile/display using request-local state. The active process pool is bounded. Profiles and saved page URLs survive sleep/restart/eviction; `browser_checkpoint.py` swaps a task's page-address note into place whole (staged, flushed, renamed), and a missing or unreadable note starts that browser on a blank page. No two writers share a mutable Chrome profile.
  Before permitted browser work reuses an idle entry whose owned Chrome process exited, it closes the
  old driver and creates a fresh Chrome on the same task display/profile. The control epoch and
  input references are invalidated; the last safe address is restored without replaying input.
  Peer browsers and native windows remain. Native-only work, passive viewing and private Take over do not trigger
  replacement, and task/lease validation still precedes allocation and input. On the user's own
  computer a Hand back never replaces a Chrome whose shown window the user closed: it checks no
  page and leaves the start to the next browser work (`this-computer.md`).
  A task browser nothing has used for 30 seconds (no request, no turn held, not in the user's
  hands, and no capture or teaching running) has every tab frozen through Chrome's page
  lifecycle; any non-passive use thaws it first, and its window is minimized and restored,
  since a thawed page otherwise runs as if hidden. Passive Screen viewing shows the last frame
  without thawing. Measured 2026-10-21: two idle marketing-page tabs held Chrome at about four
  CPU cores, frozen about 2% of one; on a 2-vCPU machine idle tabs alone can starve the service.
  `idle_closing.py` says when an idle task browser is closed to its page note (once a minute: 30
  idle minutes, or 5 while memory runs low, oldest-idle first, at most 5 a check); idle there also
  means no parked page and no command, app, recording or teaching of the task running
  (`Terminal.task_active`). The close is an ordinary one, logged with its reason, and the task's
  next browser request reopens it on its last page
  (`docs/adr/2026-10-29-idle-task-browsers-close-to-their-page-note.md`). On the user's own
  computer the rule is `ON_THIS_COMPUTER`: closed once its run lets go unless the Screen
  watches it, else after 10 idle minutes, its caches deleted with it, and a page a Secure Form
  waits on kept (`this-computer.md`).

- `chrome.py` passes only allowlisted runtime variables into Chrome, including task display and
  clock settings, and on Windows the system folder and the user's own (`SYSTEMROOT`, without
  which Chrome can't reach the network). What differs by platform (these, the flags only a Mac or
  Linux reads, the user agent's platform) is one table, `_PLATFORMS`, and
  `tests/test_chrome_on_each_platform.py` checks each platform's command line and environment. Arbitrary service variables and service credentials are not inherited.
  `tests/test_process_credentials.py` checks the actual child process and normal page reading;
  the terminal companion checks child-process environment isolation. The engine's value matcher
  stays on the engine; no provider secret is sent here for redaction.
  Each profile's disk cache is capped at 64 MiB, Chrome runs without component updates (they
  put about 80 MB of speech and suggestion models in every task's profile), and Chrome's caches
  and downloaded components (never cookies, local storage or sign-ins) are dropped from a
  profile as a Chrome starts on it and from every task profile as the service starts, so tasks'
  profiles can't fill the project disk they live on.

- A DOM operation's deadline includes parked-tab preparation and recovery of an unresponsive tab. Recovery creates a blank replacement and confirms the old target closed before reloading its saved URL; an expired reload or unconfirmed close must not create another rendering copy. Driver shutdown remains in `browser_startup.py`, after Chrome has closed. Controlled SDK handlers run in request-owned tasks; `browser_events.py` fences queued descendants and cancels/joins running descendants before a timed-out request returns or Take over begins. Event history preserves child completion. An SDK-only interrupted DOM operation or page read/capture returns a fixed, value-free 504; actual request cancellation still propagates. See `docs/adr/2026-10-20-browser-recovery-shares-the-operation-deadline.md`.

ReadySession reconnect preserves0.13.11's success path and backports upstream ccd22fef failure
cleanup: discard replacement client/manager/focus before shielded teardown, finish teardown
through repeated cancellation, then propagate the original error/cancellation. Recovery does
not replay page actions. Five real-Chrome transport-fault cases verify cleanup and later reads.

Page calls (the privacy checks among them) share one Chrome session per tab (`TabPage` in
`browser_startup.py`): browser-use's own page object attaches a new one each time and never
detaches it, and Chrome sends every page event to every one. The session is kept, never detached
after use: browser-use picks any of a tab's sessions for its own calls, and saved sign-ins and
dialogs stay on the one they were set up on. browser-use learns a tab's title and address only as
a session attaches, so each use of the kept one asks Chrome for them. The dialog audit and a parked page's send each keep a
session of their own.
