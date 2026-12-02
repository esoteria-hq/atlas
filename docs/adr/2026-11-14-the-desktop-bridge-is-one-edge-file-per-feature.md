# The desktop bridge is one edge file per feature

Status: accepted (2026-11-14).

Everything a window can ask of main was one shape (`preload/bridge.ts`, 671 lines), one channel
table (`channels.ts`), one preload file building `window.atlas`, and handlers wired in main's start
file (`main/index.ts`). A new call edited three or four shared files. Now each feature is one
**Edge** file under `desktop/src/preload/edges/`: its members of `window.atlas` (added to
`AtlasBridge` by declaration merging), the channel that carries each part, and, in its first lines,
the main module that answers it. The preload builds `window.atlas` from every edge file it finds
(`preload/edge.ts`). Main answers an edge with `answer(edge, { member: handler })` and tells a
window with `tell(contents, event, value)` (`desktop/src/main/answer.ts`), both typed by the member.
A new call adds to its feature's file; a new feature adds a file. This is Dune's typed edge per
owner, declared once and read by both sides (`~/code/atlas-studies/grokbot/DUNE.md`, sections 3 and
5), without its machinery.

Mistakes fail where they are made, each naming the fix. Lint keeps Electron's IPC to `answer.ts` and
the preload (`desktop/lint/config.mjs`). Two edges declaring one channel or member fail as the
window loads, naming both files (`tests/main/edge-catalog.test.ts`), and a second answer to a
channel throws. Once main has started, `answeredAll` names every declared call nothing answers: it
stops main in development, tests and a verify run, and a packaged build writes it to its fault log
instead, so a call nobody makes never stops a user's Atlas.

No boundary moved. The renderer still reaches the outside only through `window.atlas`, whose shape
and every channel name stayed as they were: `tests/main/window-atlas-pin.test.ts` records what each
member sends main and gets back, and a change to it asks to be recorded again.

## Considered options

- **Keep one shape, one table and the wiring in main's start.** Rejected: every new call edited
  shared files, the reason for the change.
- **Dune's edge machinery as it is.** Rejected: Atlas took the idea (one declaration per owner, read
  by both sides, checked at start) and kept `window.atlas` as it was, rather than a new bridge the
  renderer would have to move to.
