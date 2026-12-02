# Onboarding requires four permissions and asks for folders, not Full Disk Access

Status: accepted. Replaces two choices of
`2026-11-06-onboarding-asks-for-every-mac-permission.md`: every row required, and Full Disk
Access standing in for the folder prompts. The rest of that record stands.

Let Atlas in held seven rows, each required, and the seventh was Full Disk Access: the whole
disk, no prompt, a trip to System Settings, sometimes the + button, and a reopen. At the window's
opening size the list didn't fit, so that row sat under a scroll. A user who only wanted to try
Atlas had to finish all of it first.

Now Let Atlas in on a Mac requires only what talking to Atlas needs: Microphone, Accessibility,
Input Monitoring and Screen Recording. Two rows sit under them, to allow now or later:

- **Your calls** asks for meeting audio and calls in the browser with one press, and reads as
  allowed once both are.
- **Your files** asks macOS for the folders Files reads, one prompt each, one click each, with no
  System Settings and no reopen. On a new Mac those are Desktop, Documents and Downloads: iCloud
  Drive starts left out of Files, and switching it in is the press that asks for it.

Full Disk Access is asked only where something needs it: when iMessage or Commands is switched
on. It still opens the folders for a Mac that has it.

A folder's first opening is what brings up macOS's prompt, and macOS has no way to read a folder's
permission without opening it. So Atlas remembers which folders the user's own press asked for
(`folders_asked` in `desktop-state.json`) and opens only those: one never asked for waits,
unopened, and no prompt comes at a moment nobody pressed for. The presses are onboarding's Your
files, switching Files or a folder on in Connectors, Settings › Permissions, and Allow on a chat's
"Waiting for permission" card. A folder refused before gets no second prompt from macOS, so its
Files and Folders page opens instead.

A row the user skipped is asked where its feature is switched on, never mid-call: a recording
that lacks meeting audio is offered before it starts, and Files waits until the user allows it.

While a just-paid Atlas is being built, the window shows Let Atlas in rather than the Setting up
screen. The permissions are this computer's alone and need nothing from the server, so the minute
is spent on them; Open Atlas pressed before Atlas is ready waits on Setting up, then Home.

Each row has one key, Allow or Turn on, and nothing else: no sentence under it, no second key,
and the key keeps its word while macOS is asked. The user presses it, allows or switches Atlas on,
and the row turns to Allowed by itself.

Every Turn on that finds its switch off first clears Atlas's own entry from System Settings' list
(`tccutil reset`), then asks. A switch an older or differently signed Atlas left there reads on
in the list and off here, and macOS won't add this Atlas beside it; the user had to remove it
with − and add it with + (2026-10-22, again 2026-11-13). Clearing was once a launch, before the
first ask, for fear a second clear would take a switch just turned on. But every read is fresh,
so a switch the user has really turned on reads on and is never cleared: one that still reads off
is either untouched or stale, and clearing is right for both. Driven 2026-11-13 on a build
re-signed as a later one: all six rows read off with their switches still on in System Settings,
and one press of Turn on brought each back with no − or +.

A smoke build (`package-desktop.mjs --smoke`, Atlas Dev) is signed ad hoc. Unsigned, macOS showed
its switch on in System Settings and never gave it the permission, nor listed it for Input
Monitoring (2026-11-13), which is what a developer met on every local build.

## Considered options

- **Keep every row required.** No prompt can ever arrive later, but the first run is as long as
  its longest row, and the user chose a short first run with the rest asked where it is used.
- **Ask for iCloud Drive in the same press.** Files would read it from the start, but it is a
  fourth prompt the row doesn't name, on the first run. The user chose three; a Mac set up before
  this, with iCloud Drive still left in, is asked for it in the same press.
- **Open the folders at launch and let macOS ask.** No stored state, but three or four prompts
  land at once over whatever the user is doing (live 2026-11-06).
- **A second key, Reset and ask again, on a switch that stays off.** Built first; the user found
  the extra key and its sentence clutter, and the one key can do the same work safely.
