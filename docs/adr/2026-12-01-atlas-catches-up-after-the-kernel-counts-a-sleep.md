# Atlas catches up after the kernel counts a sleep

Status: accepted (2026-12-01).

## Context

A self-hosted Atlas runs `atlas serve` under launchd on the user's Mac, or under a systemd user
unit on Linux (`scripts/install.sh`). The desktop app may be closed. While the Mac sleeps, nothing
runs. Before this change the engine only noticed a sleep by accident. The scheduler took each
overdue routine on its next pass, but missed-run cards said "Atlas wasn't running". The Round
marked slots missed only as the engine started. Gmail was read again after 15 quiet minutes
(`quiet_sources`), but Microsoft and the rest waited for a notice that may have been dropped while
the Mac slept. Nothing told the user that their Mac had slept or what Atlas did about it.

The engine has to tell a real sleep from things that look like one: the screen unlocking, the
network dropping, or the wall clock being set.

## Decision

- **The engine reads the kernel's own count of time asleep.** Linux counts sleep in
  `CLOCK_BOOTTIME` but not in `CLOCK_MONOTONIC`. macOS counts it in `CLOCK_MONOTONIC_RAW` but not in
  `CLOCK_UPTIME_RAW`. Each pass reads the gap between the two (`api.wake_catch_up.kernel_gauge`).
  A growth of at least one second between readings counts as sleep. Unlocking the screen, going offline and
  setting the wall clock move neither clock, so none of them reads as a sleep. Only the engine profile marked self-hosted by local setup follows the kernel clock.
- **The catch-up reuses the existing rules and keeps no second scheduler.** In the pass that sees
  a sleep, before the scheduler's step, one transaction keeps the sleep, the routines whose runs
  fell due, the Round slot current at the wake and every reader `source_catch_up.wake_all` woke.
  That is the step engine start already uses: each reader reads on from its own cursor. The
  scheduler then takes up one run per routine, the latest whose start has come with the earlier
  ones passed, or a missed-run card past its catch-up window that now says the computer was
  asleep. The Round runs the current slot only, and records the
  slots that passed while asleep as missed. A run that needs the user waits on its card as
  usual, so no approval is skipped.
- **The Trail record works out its state when it is read.** Nothing about progress is stored.
  `store.trail_sleeps` reads each routine's run and task, the Round slot and each reader's
  acknowledged wake. The record says "Catching up" while any of them is still to happen, and
  names what didn't finish.
- **Restarts.** The gauge reading is kept with the sleep, so an engine that starts again finds no
  second sleep. A sleep while the engine was stopped is found when it starts, if the boot is the
  same. A reboot resets the count and reads as no sleep.

## Considered options

- **The desktop's `powerMonitor` resume event, sent to the engine.** The app already hears it
  (`desktop/src/main/wake.ts`). But the self-hosted engine runs without the app, and the signal
  would need a new request and a live socket at the moment of waking.
- **A gap in the wall clock between passes.** Setting the clock or an NTP step looks the same as
  a sleep, and a frozen process (a debugger, a stopped job) looks the same too.

## Consequences

- If macOS runs Atlas during a Power Nap, the preceding sleep can have its own
  record. The catch-up repeats harmlessly: the wakes, the scheduler and the Round are all
  idempotent.
- Proving a real suspend needs a machine that may sleep. The CI and Linux verify container never
  sleep, so their runs drive the engine with a scripted gauge.
