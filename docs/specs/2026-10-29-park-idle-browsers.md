# 21: Park idle browsers when memory is low

**What to build:** Idle task browsers are parked after 30 idle minutes, or 5 when free memory drops under 15%, at most 5 per check, with their page note kept so they reopen where they were. New tasks no longer queue behind idle browsers.

**Blocked by:** None (can start immediately)

**Status:** done

- [x] Tests with a fake memory reading park the right browsers in order
- [x] A parked task's browser reopens on its last page
- [x] Running commands, Take over and capture are never parked (capture by code only; see Comments)

Spec: `docs/specs/2026-10-29-cloud-computer.md`.

## Comments

- **Term.** "Park" already means a page held for the user's send (`GLOSSARY.md`, Parked page), so
  the code and docs say *closing an idle browser*. Decision recorded in
  `docs/adr/2026-10-29-idle-task-browsers-close-to-their-page-note.md`.
- **Rule.** `cloud_computer/idle_closing.py`: once a minute, 30 idle minutes, or 5 while memory
  runs low (MemAvailable under 15% of MemTotal, or `/proc/pressure/memory` `some avg10` over 10%;
  the 10% is my pick for Grok's "pressure rises"), oldest-idle first, at most 5 a check.
  `Browsers.close_idle` closes one browser per hold of the pool lock, so other tasks' requests go
  between closes. A frozen browser is thawed first so write-back reads running pages.
- **Idle** = no request, no turn held, Atlas in control (Take over, and so teaching, keeps it), no
  parked page, no command or app of that task running (new `Terminal.task_active`, also over the
  terminal runner's socket), and no recording or teaching anywhere (captures/teaching only expose a
  machine-wide flag, so one recording keeps every browser, as it already keeps every page
  unfrozen). A live lease alone no longer keeps an idle browser.
- **Tests.** `cloud_computer/tests/test_idle_browsers_close.py` (real Chrome, injected clock,
  memory reading and check timing) and a runner case in `test_terminal_runner.py`. Capture can't
  run headless on a Mac (it needs a task's Linux display), so "capture is never closed" is covered
  by the code path, not a test; the Linux conformance run is where it could be added.
- **Left.** The figures are Grok's, not measured on Atlas's machines. Passive Screen viewing does
  not keep a browser (it stays idle, as for freezing), so a user only watching sees its display go
  after the idle time.
