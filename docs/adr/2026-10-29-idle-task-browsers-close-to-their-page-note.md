# Idle task browsers close to their page note

Extends `docs/adr/2026-10-21-browser-capacity-follows-the-machines-memory.md`.

The cloud computer keeps a fixed number of task browsers. A browser stayed open while its task's
lease was live, even when nothing had used it for an hour, so a new task waited behind it ("the
cloud computer is still busy") and an idle Chrome held memory the machine was short of.

The service now closes idle browsers. Once a minute it closes task browsers idle for 30 minutes, or for
5 while memory runs low (MemAvailable under 15% of MemTotal, or `/proc/pressure/memory`'s `some
avg10` over 10%), oldest-idle first, at most 5 a check. Idle means no request, no run holding its
turn, Atlas in control (no Take over, so no teaching), no parked page waiting for its send, no
command or app of the task running and no recording anywhere. A close is an ordinary close: the
sign-ins and password managers are written back and the page note saved, and the task's next
browser request reopens it on that page. Each close and its reason go to the service log.

"Park" already names a page held for the user's send (`GLOSSARY.md`, Parked page), so this is
called closing an idle browser.

## Consequences

- Only the last page's address comes back. Other tabs, a half-typed field and the page's scroll
  position are lost; the next request reads the page again.
- A closed browser costs a Chrome start (a few seconds) on the task's next browser request.
- A queued task takes the freed place on its next ask, as after any release.
- The 30 and 5 minutes, 15%, 10% and 5 are picked, not measured
  on Atlas's machines.
