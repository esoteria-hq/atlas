# The cloud browser keeps the clock of where it browses from, and types and points like a person

LinkedIn, Sales Navigator and CRMs watch how their pages are used. Atlas's cloud browser gave
itself away three ways: text landed a key every millisecond or two, a click came with no pointer
movement before it, and its clock was the user's while its address was an Amazon data centre's in
Ohio. Grok Bot changed all three on 9 Nov 2026: its browser "types one character at a time and
moves the mouse on every website it fills in" (changelog v0.78.1, quoted in
`~/code/grok-re/updates-2026-11-09/platform.md:376`; the code is `mcp/playwright-human-input.ts`,
bundled at `~/code/grok-re/static/sand-host/x-00b0aa1/sand-host/host-main.cjs:676828`), and its
box looks up where its connection comes out and keeps that place's zone
(`sand-egress-timezone.mjs`, same build, `box-runtime/sand-egress-timezone.mjs:23`). Atlas copies
them.

This reverses one part of `docs/adr/2026-10-12-the-reps-clock-follows-their-computer.md`, <!-- allow-word: rep -->
which gave the cloud computer's browser the user's clock and rejected an IP lookup. That
rejection was about the user's own zone, which a VPN or an office network hides; here the lookup
is of the cloud computer's own address, which nothing hides, and the user's zone still comes from
their computer for everything else (routines, the model's "now", commands and apps on the cloud
computer).

- **Typing.** Each key is held 60-100 ms with 30-70 ms between keys, scaled down so one field
  takes at most 9 s: Grok Bot's `KEYSTROKE_HOLD_MS = [60, 100]`, `KEYSTROKE_GAP_MS = [30, 70]` and
  `KEYSTROKE_TYPING_BUDGET_MS = 9e3` (`host-main.cjs:676246-676248` in the build above). A page
  slow to take each key makes typing slower than that pace, so the 9 s are measured by the clock:
  once they have passed, the rest of the text goes in at once, and a long InMail or CRM note never
  outlasts its action's 25 s. A US keyboard's keys go as Chrome key input; other characters and
  line breaks are inserted as text, so a line break is never an Enter that sends the page. Date,
  time, colour and range controls are still set whole, as browser-use sets them.
- **Keys go only where Atlas typed.** Before the first key, every four keys and before every
  space (which presses a focused button), typing checks the field still has the focus and the
  user hasn't taken over; if either changed it stops there and says how much went in. So a page
  that moves the focus can't have Atlas's keys press its buttons, and Take over waits at most a
  few keys.
- **Pointing.** Before a click, a hold or a drag's start, the pointer glides from where it last
  was on that page along a slight curve, in 8 to 24 moves 8-18 ms apart (more moves for a longer
  way). Grok Bot's own curve is not in its shipped files (its drag moves in 12 even steps,
  `host-main.cjs:637209`), so these numbers are Atlas's. The pointer then rests on the target
  200-300 ms, as a hand does, so a menu that opens on hover a moment later (many sites wait
  100-300 ms) shows before the checks that let the press go. When the glide itself moved the
  target (a menu the pointer passed over opened above it), the pointer follows it, twice at most,
  as a person's eye does; covered, before the glide or after it, it isn't pressed, nor clicked by
  a script's click instead. The parked send's click and the checkout's pay click glide too, with
  the parked page's checks and the checkout's site check run again after the move; a Send the
  glide or the rest left covered or moved isn't clicked, and the page is "changed", not sent; the
  parked send presses Send itself, where its last check found it. So do
  `browser_run_code` scripts' typing and clicks, with the same checks.
- **Clock and languages follow where the browsing comes out:**

  | Route | Time zone | Languages |
  |---|---|---|
  | Mac route | the user's own (the browsing comes out where the user is) | English as the user's country writes it, then English (`en-IN,en`) |
  | Cloud route | where the cloud computer's address is, found once as the service starts; Ohio is `America/New_York` | English as that country writes it (`en-US,en`) |
  | Cloud route, nobody could say | the user's own, as before | from the user's zone |

  The lookup asks ipinfo.io and ipwho.is, Grok Bot's `EGRESS_GEO_PROVIDERS`, with its 5 s and
  64 KiB limits (`sand-egress-timezone.mjs:23-48`); Grok Bot's separate consistency check finds
  the exit's country through Cloudflare's trace instead (`platform.md:379`). Grok Bot asks its
  providers one after another; Atlas asks both at once and takes the first's answer, the second's
  when the first has none, so a first that never answers can't use up the time a Chrome starting
  waits for it (6 s, and only that task's request waits). The country comes from the zone by
  tzdata's `zone.tab`, or from the lookup. Languages stay English because the user reads Atlas's
  pages in English; naming the country is what Grok Bot's consistency check counts as a match
  (`box-runtime/sand-locale-consistency.mjs:116`, `mismatchVerdict`). Only the Accept-Language
  list moves; Chrome's own locale, and so the date format pages use, stays US English. Commands
  and apps keep the user's clock.
- **A route change reaches a running Chrome between runs.** When the Mac route attaches or goes,
  or the cloud's exit becomes known, a Chrome keeping another place's clock starts again on the
  right one at its task's next request that begins a run (a run other than the one that last
  took the browser and hasn't let go; no turn held, nothing parked, no download under way,
  nothing else of the task running), on its last page as after an idle close. A run under way
  keeps its Chrome, however long it thinks between steps, so nothing it typed or opened is lost
  mid-step.
- **Times stay right both ways.** Each page answer carries the zone its browser keeps
  (`Page.time_zone`). When that isn't the user's (compared by current name, so Chrome's
  `Asia/Calcutta` is the user's `Asia/Kolkata`), the page step tells the model: a time the page
  shows is in that zone, and so is a time typed or picked on it (a meeting booked, a post
  scheduled, a due date), which it converts the user's time into first. When the user's zone is
  unknown, it says so and asks the model to ask the user before booking a time.

## Considered options

- **The user's clock on both routes (as before).** Dates on pages would always be the user's, but
  a browser in Ohio keeping Indian time is exactly the mismatch Grok Bot now avoids.
- **A per-tab zone override over the Chrome protocol, as Grok Bot's governor does.** It covers a
  page but not its workers or frames from other sites, which still read the process's zone, and
  it is lost whenever the driver's page connection detaches
  (`docs/adr/2026-10-12-the-reps-clock-follows-their-computer.md`). A zone in `TZ` as Chrome <!-- allow-word: rep -->
  starts covers every one; a route change reaches it by starting Chrome again between runs.
- **Starting Chrome again the moment the route changes.** A run mid-step would lose what it typed
  and the page it was on; between runs nothing is lost.
- **Looking up the Mac route's exit too.** The user's Mac already reports its zone, and asking a
  lookup service would send the user's home address to it.
- **The exit country's own language.** A German address would get German pages that the user
  then reads through Atlas in German.

## Consequences

- A Chrome keeps the clock and languages it started with until its task's next run begins
  after the route changed, or it next starts for another reason (idle close, sleep).
- Every cloud computer asks ipinfo.io and ipwho.is once per service start where its own address
  is; nothing about the user goes with it. Until the answer comes (6 s at most for a Chrome
  starting), and if none does, the user's clock stays, and the lookup is tried again after five
  minutes.
- Typing a field takes up to 9 s more, inside the action's own deadline; a short note about a
  second. A click takes a tenth to two fifths of a second more.
- Saved-password, one-time-code and card fills still go in whole through the private fill, as
  Grok Bot's credential fill does unless a site is listed for its trusted keystrokes.
