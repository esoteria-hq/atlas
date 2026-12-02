# The rep's clock follows their computer

Each rep works in their own time zone, and it moves when they travel. The server runs on UTC, so
Atlas needs the rep's zone for everything time-based: the model's "now", a calendar's "today",
mail searched by day, Instantly's send windows, the cloud computer's clock and when routines run.
Atlas takes the zone from the rep's computer. Each computer's device line reports the zone its clock
is in, in its hello and again whenever the zone moves. The desktop reads the zone fresh at launch,
every five minutes and on wake, because an app's own `Intl` keeps the zone it launched in. A Mac
reads where `/etc/localtime` points; elsewhere a new process's `Intl` is used. The rep's time zone
moves only when one computer's *own* zone changes, and a computer's first report counts as a change.
A desktop left on at home that keeps saying its old zone never pulls the rep back from a laptop
abroad. Old Atlas made the same choice for the same reason
(`apps/daemon/src/devices`, its ADR "The owner's clock follows their Mac").

The engine keeps a zone by its current IANA name, from the tzdata package Atlas carries rather than
whatever the server has installed. Macs and Chrome still say `Asia/Calcutta`, which a stock Ubuntu
24.04 no longer lists. A name that is no zone is logged and left. Account shows the zone and the
computer it came from, read-only.

Routines follow the rep: a routine keeps the rep's time zone wherever they are, and the scheduler
moves a routine's next run when the rep's zone moves. The exception is a routine where the rep
named another place's time ("9am New York time"), which stays on that zone. A one-off keeps its
moment, as a calendar event does. The model never does clock arithmetic: it words a one-off as a
local date and time, and the engine turns that into the moment in the routine's zone. Features
not built yet (the morning brief, reminders, quiet hours, working hours) must keep the rep's time
zone through `config.rep_timezone()` or the routine machinery, never the server's clock.

## Considered Options

- **The rep sets their zone in Settings.** People don't update a setting when they fly, so a
  routine would fire at 3am after a trip.
- **The calendar account's zone, or IP geolocation.** The calendar's zone is another setting people
  forget. IP geolocation is wrong behind a VPN or a corporate network, and it is a location lookup.
- **Whichever computer connected last wins.** This was the first build. A second computer at home
  flipped the zone back on every reconnect.
- **Each routine keeps the zone it was made in.** This was the first build. A brief made in
  Bangalore arrived at 10:30pm in New York.

## Consequences

- A Chrome already running on the cloud computer keeps the zone it started in until it restarts
  (idle sleep, eviction or its task ending). Commands, apps and any Chrome started after a move
  use the new zone. Chrome's per-page zone override would cover open tabs too, but it is lost
  whenever the driver's page connection detaches.
- Routines saved before this change follow the rep, because nothing recorded whether the rep had
  named a place.
- Each computer's first report after the upgrade counts as a change, so that one time the computer
  that reports last decides the zone.
- The calendar's zone is read and shown, never used as the user's clock (2026-10-25). A live test
  with the computer on New York time and the calendar on Pacific moved a 9:15 Pacific meeting to
  6:15 Pacific: the model converted the time itself and no card named a zone. So the calendar
  tools take a named IANA `timezone` for the times they are given, as routines do; each event's
  and the primary calendar's own zone is kept and shown beside the user's; every time on a
  calendar card names its zone; and the `[Now: …]` line says, as a fact, when the calendar keeps
  another clock than the computer, so Atlas can ask once which a rule or time means.

Partly superseded by `2026-11-09-the-cloud-browser-keeps-the-clock-of-where-it-browses-from.md`:
the cloud computer's Chrome now keeps the clock of where its browsing comes out, the user's on the
Mac route and, from the cloud, the zone of the cloud computer's own address, looked up by IP. A
Chrome on another clock starts again when its task's next run begins. The user's own zone still
comes from their computer, and commands and apps on the cloud computer keep it.
