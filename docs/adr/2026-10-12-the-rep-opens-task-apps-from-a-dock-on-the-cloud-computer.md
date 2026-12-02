# The rep opens task apps from a dock on the cloud computer

Every task display shows a wallpaper and a dock (tint2). The current default apps are Chrome,
Terminal, Files and Editor (updated by
`2026-10-26-cloud-web-app-destinations-and-native-office-backend.md`), so the Screen looks like a desktop rather than black, and the rep can open apps
themselves. Until now only Atlas opened native apps (`computer_open`). The rep chose the dock
inside the screen, as Grok shows it, over buttons drawn by the desktop app beside the screen.

A dock button never runs an app. It runs `cloud-computer launch <app>`, which asks the service over
the display's launch socket (0600, the service user's alone, so a task's apps can't reach it).
The service opens a native app only while the rep holds the cloud computer, through the same
sandboxed per-task launch as `computer_open` (bubblewrap as cc-terminal, the task's folders only,
the display's authority by descriptor), and only names on its list; Chrome is brought to the
front. Atlas can't use the dock: its clicks outside the observed app window stay refused, and a
launch while Atlas holds control is refused. Apps the rep opened close at Hand back, as Atlas's
close at Take over.

This amends `docs/adr/2026-10-10-native-apps-use-task-private-display-capabilities.md` and the
fail-closed surface rule in `docs/adr/2026-10-11-cloud-apps-extend-task-private-display-control.md`:
the dock is an always-present window outside the supported apps. It passes the surface check only
by the window ids recorded as it starts, before Chrome or any app exists, never by its class or a
property an app could set; any other unknown window still fails closed.

## Considered options

- **Buttons beside the screen, drawn by the desktop app.** Safer (no new window on the display),
  but the rep wanted the dock inside the screen.
- **A stock launcher that runs apps.** Rejected: it would start them as the service's user,
  outside the task sandbox and beside Chrome's profile.
