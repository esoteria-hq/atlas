# The main process and its log

The main process: opening at login, the preload's edges, the native helper's commands, a test profile, the desktop's log and timings, what happens when something fails outside a page, and how every window's page is guarded. Moved from `desktop/AGENTS.md`.

- **`src/main/`** (Node): windows, hotkeys, tray, updates, and supervising the native helper.
  Agent logic lives on the server. An installed Atlas opens at login (`main/open-at-login.ts`), so
  the device line and meeting detection run after a restart before anyone opens it: switched on
  once at its first start (`open_at_login_set` in desktop-state.json), never again, so a user who
  turned it off stays off; started at login it opens no window (Windows marks that start with
  `--opened-at-login`, a Mac asks the system), waiting in the menu bar or tray until the Dock, the
  tray or a second launch (the one-instance lock's `second-instance`) brings the window. Settings →
  Voice and keys › Startup has its switch, Open Atlas at login (`window.atlas.openAtLogin`, absent at the
  website, null in development and a test profile, where the row hides and nothing is set).

- **`src/preload/`**: exposes `window.atlas`, the renderer's only bridge. Each feature is one file
  under `src/preload/edges/`: its members' shape and channels. Main answers them with `answer()`
  and tells a window with `tell()` (`src/main/answer.ts`); how to add a call: `src/preload/edge.ts`.

A test profile: with `ATLAS_HOME` set, everything the desktop keeps in `~/.atlas` (`client.json`,
`desktop-state.json`, `device.json`, drafts, meeting files, the update receipt) lives there instead
(`main/atlas-home.ts`, the engine's rule), and Electron's app data moves to
`$ATLAS_HOME/desktop-data` with its own one-instance lock. The speaker model stays in
`~/.atlas/models`, one download per computer. The `verify-atlas` skill runs on this.

## The desktop's log and timings

`main/log-file.ts` keeps the desktop's own log on this computer: main's console and every
window's warnings and errors, in `$ATLAS_HOME/logs/desktop.log` (else `~/.atlas/logs`), rotated
at 5 MB with three kept. `main/log-redaction.ts` scrubs labelled credentials, bearer/basic
values, sign-in codes in URLs and this computer's current Atlas token (including common
encodings) before console output, files or error listeners. The log stays on this computer
until the user sends it (below); only scrubbed error text and Compose timings reach the engine.
`main/beats.ts` (`desktop.beats`) records each press's key down, working, sent (with its session),
answered, typed (where, or left on the clipboard) and failed, never what the user said, in 300
characters at most; and each error the log writes (`beatErrors`), its first 4,000 characters:
one the main window's own page logged (a `[window]` line from it) with the session of the chat
open in it then (the window says which through `window.atlas.mainWindow.openChat`,
`lib/use-tell-open-chat.ts`; none off a chat; `windows.ts` `chatOf`), any other (main's own, such
as `[keys]` or `[device]`, or another window's) with none. They go over Compose's own connection
as they happen, wait in order while the engine is out of reach (at most 500, the oldest dropped
first), and a batch the engine refuses is dropped, but for one an engine from before errors kept
4,000 characters refuses as invalid: that batch goes again once with each error cut to 300, and
only if that is refused too is it dropped. The engine joins them to that run's Trace (`atlas trace
show`, `timeline`); one with no session, or naming a session the engine no longer holds, shows
only in the timeline and is deleted after 90 days.

Help, Save a debug report… (Mac menu bar; off a Mac, which has no menu bar, the tray's menu,
`tray.ts`) saves one zip the user attaches to a GitHub issue (`main/debug-report.ts`,
`docs/adr/2026-12-03-a-debug-report-is-a-file-the-user-attaches-to-an-issue.md`). With a chat open
in the main window (`chatOf`), a message box asks Include this chat (what Atlas did in it,
without its words), Include its words too (its messages and what Atlas read for it), Logs only or
Cancel; a save
dialog suggests `atlas-debug-report-<day>.zip` in Downloads; the desktop posts its log files
(`desktop.log` and its rotated ones, oldest first, gzipped, at most 10 MiB) to `POST
/client/debug-report`, naming the chat's session when the user included it (and `words=1` for
its words), and writes the zip
the engine answers. A message box then says what the report holds and that GitHub issues are
public, so read it first and remove anything private, with Show in Finder, Open a GitHub issue
(the repository's bug report form) and Done. When there is no report a box says why in one
sentence: signed out, out of reach, the chat gone, too large, refused, or not saved there. A
cancel at either question ends it. Credentials are masked as the log is written (`scrubLog`) and
again in the report, but nothing else is taken out: the log can hold a coding job's output, names
that were on screen and window errors quoting what the user typed. It changes nothing on the
engine, so it carries no request key. A verify run can't press a native dialog's buttons, so
`$V menu help-debug-report chat=… save=… then=…` hands the answers in with the click
(`serveVerifyMenu`, `scriptedDialogs`). The log is the signed-in user's: signing out empties it
and deletes crash reports not yet sent (`answerSignOut`'s `forget`), so neither reaches the next
user.

Every beat is first counted on this computer (`main/speech-counts.ts`):
numbers only, by local day, into `$ATLAS_HOME/speech-counts.json` (else
`~/.atlas/speech-counts.json`). A press's and Dictate's kinds are counted, and for a press and its
answer only `where`, `look`, `follow`, `shown`, `outcome` and the run's status; never a word, an
app's name, a session or a time of day. It is written at most once a second, swapped in whole,
newest day first with each day's keys in order, so the user reads it with `cat`; no screen shows it
and nothing sends it. The words the user is given: `Your speaking counts are on your Mac. In
Terminal: cat ~/.atlas/speech-counts.json`. `main/compose/press-time.ts` holds a press's time and
hands it out once, so an answer to Atlas's questions is never counted as a press.

When something fails outside a page: `main/main-faults.ts` writes any exception or rejection
nothing in main caught to this log with its stack, and Atlas keeps running (Electron's default
dialog is gone). A window whose page process dies (main window or capsule) is reloaded in the same
window (`main/renderer-recovery.ts`), up to 3 times a minute; one more and a native dialog asks
Reload or Quit Atlas, unless its `held` port says the could-not-start window stands in
for it, when a death is only logged. A launch counts as started once the main window has mounted
(`window.atlas.mainWindow.started`, from MainWindow's first effect) and stayed up 10 seconds; until
then it fails when the page fails to load, hasn't mounted within a minute, dies twice, or main
throws while starting. The could-not-start window (`main/startup-recovery.ts`, Electron's side
`startup-window.ts`) then stands in for the main window: a sealed data: page with no script, in the
crash card's look, light or dark with the system. It offers a ready update (installed whatever the
keys say), else the installer of the last version that started on this computer, linked on the
update feed by its fixed name, plus Copy details and Quit Atlas. `startups.json` (`main/startups.ts`)
keeps that version and the one that couldn't start; the updater never installs the latter on its
own (`heldBack`), only when the user chooses it. A quit stops the watch, so a sign-out never shows
it. The capsule's replacement renderer is told what shows first, and a Dictate
or Compose take its mic was hearing is cancelled. A GPU or utility process that dies is logged.
Electron's crash reports (minidumps) are written to `logs/crash-dumps` beside this log, and
`main/crash-reports.ts` sends each finished one to the user's own Atlas server (`POST
/client/crashes`) at launch and ten seconds after any process dies, deleting it once the server
keeps it (`docs/adr/2026-11-02-desktop-crash-reports-go-to-the-users-own-server.md`). A second launch starts nothing of its
own; it only brings the first one's window forward.

Every window's page (main window, capsule, ring and any to come) is guarded as Electron makes it
(`main/window-guards.ts`, from `web-contents-created`), since a page loaded there would get
`window.atlas` and the engine's token: it opens no window and never navigates, web and mail
links going to the user's browser; a frame holds only a sealed page; and Electron's permissions
are refused except the microphone (audio only) and Copy link's clipboard write, both only for
Atlas's own page (`main/app-page.ts`: the packaged `index.html`, or the dev server in development;
a packaged Atlas ignores `ELECTRON_RENDERER_URL`, so it never loads another page as its own). It is
the file a frame's address names, however the address encodes it, so a `%` or a space in the
folder Atlas is installed in changes nothing.
Main answers a `window.atlas` call only from that page in a window's top frame (`main/answer.ts`,
`register`): a frame inside it (a sealed page, an MCP App) or any other page is refused.
That page opens sockets only to the engine `client.json` names and this computer's: main adds a
policy to the page as it loads, and refuses any other socket the page opens, which holds an engine
at an IPv6 address, which a policy can't name, as tightly.
A release started with `--remote-debugging-port` or `--remote-debugging-pipe` quits before it is
ready (`main/release-debugging.ts`): Chromium opens either whatever the fuses say, and whoever
holds it runs code in Atlas's page. A smoke build and development keep them for verify-atlas. Only
`out/build.json` inside `app.asar`, which `scripts/package-desktop.mjs` writes and the asar's digest
covers, makes a build a smoke build; the stamp in `resources/` beside it is a file a Windows user can
edit.

## The native helper's commands

The native helper's commands are defined in `native/contract.md`; a command is done when the
conformance suite covers it. Main measures the helper's clock against `performance.now` at start
(`Helper.syncClock`: rounds of three `clock` round trips, the shortest kept, a second apart until
one takes 2 ms or less, as a busy launch holds the replies in main's queue and skews the measure
by up to half a trip), and `routeKeyEvent` places each key's `at_ns` on main's clock as it turns a
Windows helper's pixels into points; a key time ahead of now by no more than that half trip is
kept, as now.
