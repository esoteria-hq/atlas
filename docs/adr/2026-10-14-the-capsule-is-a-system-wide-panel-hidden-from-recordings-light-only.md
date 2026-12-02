# The capsule is a system-wide panel, hidden from recordings, light only

Apple's guidelines say a panel hides when its app is inactive, that anything on screen can be
recorded, and that a Mac app follows the system's appearance. Atlas departs from all three on
purpose, and the 2026-10-14 HIG audit asked for the reasons to be written down so the departures
read as decisions, not accidents.

**The capsule stays on every Space, over every app.** Dictate and Compose are system-wide keys:
the rep presses them while working in another app, often in full screen, so the capsule
(`desktop/src/main/capsule.ts`) is a non-focusable panel on all Spaces including full screen,
always on top, parked transparent and click-through between takes rather than hidden. Hiding a
panel and showing it again loses its all-Spaces behaviour on macOS 26 (old Atlas ADR-589), so it
is never ordered out. The window is made once the main window has shown, or by the first press
before then; it is never closed.

**The capsule is hidden from screen recordings and screenshots** (`setContentProtection(true)`;
Akash, 2026-10-14). Compose screenshots the window in front to understand what the rep is
looking at, and the capsule must never be in that picture. The cost: the rep's own screen
recordings, demos and tester captures don't show the capsule either. Showing it would mean
taking Compose's picture another way (a capture that excludes the capsule's window by id), which
can be revisited if demos need it.

Amended 2026-11-17 (Akash's ruling D4, 2026-11-10). Compose's picture was already taken by window
id (`screencapture -l` on a Mac, `PrintWindow` on Windows), which holds that window alone, so the
capsule is never in it whether or not it hides from recordings
(`desktop/native/conformance/mac_capture_context.py` proves it on a Mac with an always-on-top
window over a fixture). Hiding is now a Settings switch, Show the capsule in recordings, off by
default: on, recordings, screenshots and screen shares show the capsule and the words it heard.
The ring around the captured window stays hidden.

**The app is light only, and native menus follow the system.** The main window paints its
paper-and-ink theme in light (`color-scheme: light`, decision log 2026-10-13: light is the app's
world); the capsule pill is always dark. Atlas never sets `nativeTheme.themeSource`, so the menu
bar, the tray's and Dock's menus, right-click menus and system dialogs keep following the rep's
appearance as macOS expects. Reduce Transparency is still honoured: the dialog scrim drops its
blur and turns opaque under `prefers-reduced-transparency: reduce`.
