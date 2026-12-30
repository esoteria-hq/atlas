# Menu bar and system tray

The tray's menu and its connection state, the Mac's menu bar and Dock menu, and page requests from the tray. Moved from `desktop/AGENTS.md`.

`main/tray.ts` builds the compact native menu from current main-process state each time the
user clicks the Mac icon (Windows: right click; left click opens Atlas). Linux's tray reports no
click and opens the menu set on the icon, so there the menu is set on the icon and set again each
time the meeting, an update, Needs you, the connection or the keys change. It shows status, Open
Atlas, Start dictation, Compose, Record a meeting, Connectors, Settings, off a Mac Save a debug
report…, a ready update's Restart to update, and Quit Atlas. Needs you adds the waiting list and a count of Now items,
inside the menu: the icon in the menu bar stands alone, with no number beside it (the user,
2026-11-07). Voice starts wait until
the native menu closes, then use the existing latched gestures; the next hotkey tap or menu Stop
finishes them. A Stop never becomes a new Start when state changes while the menu is open.
Recording stays visible ahead of connection/permission faults. The status reads main's one
connection state (`SignInState.reach`, the rule in `shared/reach.ts`), which the window's banner
reads too, so the two never disagree about Atlas (the words for each state, the tray's and the
banner's, are one table, `REACH_WORDS`); it holds even while the main window is closed. Main builds
it from Compose's socket, the window's chat socket as the window reports it
(`window.atlas.reach.report`, `main/window-reach.ts`) and every sign-in check made, the window's
and Compose's: Connected while either socket is open (the other, waiting its turn, dials at once),
Checking connection… before any has opened, Reconnecting… once the last open one dropped, and
Offline only once Atlas hasn't answered for 20 seconds (no socket open, no check answered) and the
last check failed too, so a quick engine restart never says Offline. Keys unavailable names an unarmed helper without claiming
which permission caused it.

On a Mac, `main/app-menu.ts` installs the menu bar (App with Settings… ⌘,; Edit with the app's
own Undo and Redo, named through `window.atlas.menu.setUndo`, else typing's; View with the Go
pages ⌘1 to ⌘0 (`GO_MENU`), Back ⌘[, Forward ⌘], Toggle Sidebar ⌃⌘S and full screen, Reload and the
developer tools only in developer mode; Voice with the tray's `voiceItems` and Connectors…;
Window; Help with Save a debug report…, `main/debug-report.ts`, which the tray's menu offers
off a Mac) and the Dock's menu (the same voice and meeting items). On Linux it takes away the
File, Edit, View and Window menus Electron gives every window, so a Linux window has no menu bar;
a text field's own keys (copy, paste, undo) work without them. Outside developer mode, Windows
gets a short menu in place of Electron's: File, Edit, a View with only zoom and full screen, and a
Window with Minimize and Close, so Ctrl +, Ctrl −, Ctrl 0, Ctrl W and F11 still work while nothing
reloads the page or opens the developer tools, which no user's window opens either (`devTools`
off on the main window and capsule). What the window does about
a command (`back`, `forward`, `search`, `fold`, `undo`, `redo`) comes through
`window.atlas.menu.onCommand`; pages go through the tray's page request. The Dock's icon carries
the Now count from Needs you (PR #94). A right click in the main window offers
spelling and the edit items (`context-menu.ts`). The main window opens where the user left it
(`window-bounds.ts`, saved in desktop-state.json), on a display it still fits, else centred.

`windows.ts` retains a tray page request until the main renderer takes it through
`window.atlas.mainWindow.takeNavigation` and `onNavigate`; only that window can consume it.
`MainWindow.tsx` routes through its existing navigator, keeping Back and the onboarding, lost
permission and Signed out takeovers. Updates use the same guarded install as Settings, and Quit
the ordinary draft/recording shutdown.
