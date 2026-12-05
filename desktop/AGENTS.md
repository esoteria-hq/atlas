# desktop/: the Electron app (Mac, Windows and Linux)

The rules every change to the desktop keeps, then a map: one line per topic, naming the file that
holds its detail. Read the rules before you touch anything in `desktop/`, and open the topic's
file before you change that topic.

## Changing what the user sees: mock-up first

Before changing how a page, card or window looks or what it says, show the developer a mock-up
and wait for their yes:

1. Screenshot the screen as it is now with the `verify-atlas` skill (`$V screenshot`).
2. Publish an Artifact that copies that screen: its colours, type and spacing from
   `desktop/src/renderer/app/main-window.css` (`@theme`, `:root`), light and dark, with the
   current screenshot beside the proposal.
3. Build what they approved, then drive it with `verify-atlas` and compare it with the mock-up.

A change nobody can see (logic, tests, the main process) goes straight to code.

## Three layers

Three layers, each with one job:

- **`src/main/`** (Node): windows, hotkeys, tray, updates, and supervising the native helper.
  Agent logic lives on the server.
- **`src/preload/`**: exposes `window.atlas`, the renderer's only bridge.
- **`src/renderer/`** (React): pure UI.

New TypeScript follows the `typescript-best-practices` skill (`.claude/skills/`): generated wire
types, no unchecked `as`, kept data narrowed from `unknown`, exhaustive switches.

## The renderer

The renderer's checks each name the fix in their error
(`docs/adr/2026-11-09-renderer-and-engine-shape-rules.md`,
`docs/adr/2026-11-10-the-renderer-keeps-its-speed-and-look-by-checks.md`). Their detail:
`docs/guides/desktop/renderer.md`.

- A clock read in render (`new Date()`, `Date.now()`) fails `react/purity`, as React's compiler
  caches it as if time never moved: a time that must move reads `useNow(ms)` (`lib/use-now.ts`).
- A helper a card and a page both use lives outside the page folder.
- A new page edits no list of places or views; the last paragraph of
  `docs/adr/2026-11-08-main-window-pages-are-found-by-the-build.md` lists the shared files it edits
  to join the rail or Search, name its crumb, light a rail item, be a takeover, come back after a
  reload or read ahead.
- **One writer per stored value** (`docs/adr/2026-11-09-one-writer-per-stored-value.md`): a
  changed key or stored format is read from the old one once, with a test, so users keep what
  they had.

## Pages and their data

- Every page reads through `api/` as TanStack Query hooks over `api/sources.ts`, one function per
  read, its view model beside its hooks. Who serves each read is one map, `api/source-map.ts`, and
  type checking holds every member in one group (`EveryMemberInOneGroup`). When a page's backend
  exists, its group gets an engine server and the page doesn't change.
- Pages open with data, never grey lines, when the window has any
  (`docs/adr/2026-10-24-the-desktop-keeps-a-page-copy.md`).
  A page's first reads are `queryOptions` factories beside their hooks that spread `kept`
  (`api/page-copy.ts`), or `followed(page, every)` for a followed page (GLOSSARY). A read holding
  a file's bytes, an email, a Find's answers or the Vault's entries isn't `kept`, only read ahead.
- Pages keep old Atlas's frame (`components/page.tsx`: `Page`, `Section`, `Tabs`, `Empty`, and
  `Skeleton`, never a spinner or a zero).
- A page whose data the engine starts serving is seeded in the browser preview (`preview/world.ts`).

## Words the user reads

- **User-facing words.** A message for the user says what happened and what they or Esoteria can
  do; the server's detail goes to the log beside it.

## Cards

Three rules every card keeps, each in one place and held by a test:

- The top line names what the card is and where it came from. `CardHead` builds it for every card:
  the icon, the kind word (a `KindWord`, never ""), and outside a chat where it came from;
  `tests/renderer/card-top-line.test.tsx` fails a top line that is a lone icon.
- The pill says one thing. `pillSays` (`components/card-state.tsx`) decides it for every card, row
  and receipt; `tests/renderer/card-pill.test.tsx` runs every state against every category.

Every card wears one frame (`components/card-frame.tsx`) and fills its parts in one order, each
thing said once (`docs/adr/2026-11-02-cards-take-one-layout-in-atlas-look.md`,
`docs/adr/2026-11-06-cards-say-each-thing-once.md`). Three are rows under the reply instead, their
keys in the same order: a chat's Connect card, a Secure Form with a secret field and a saved
login's fill.

A card reads the same in Home and in a chat; outside a chat it adds only where it came from, its
about line, and Not now, with three differences kept on purpose: a chat's key card keeps Not now, a
website send's Send it myself shows only in the chat it is in, and a Link purchase has only Cancel
in either place ("Home and chat" in `docs/guides/desktop/atlas-cards.md`). The rest of the card
rules: `docs/guides/desktop/atlas-cards.md`.

## Packages

Bun runs no package's install script except those `trustedDependencies` names, and it names none:
add a package there only when the app or a check fails without its script.

## Tests

`bun test` runs on JavaScriptCore and Bun's runtime, the app's main process on Electron's Node: a
main-process test must not lean on what only Node does (the order `readdir` lists a folder in, an
error's words). One file: `bun run --cwd desktop test <file>`. Detail: `docs/guides/desktop/tests.md`.

- Main-process logic is tested through fakes of every port it drives (`tests/main/`).
- The main window is tested whole: `openMainWindow` (`tests/renderer/open-main-window.tsx`) renders
  the real `MainWindow` with a fake `window.atlas` and a fake engine, and tests click and read what
  the user would, by role and words.
- A wait passes its own `timeout` only when what it waits on comes less often than three seconds,
  and says why.
- A test about "today" sets the clock (`vi.setSystemTime`) instead of reading the real one.

## Map

Each topic's detail, moved from this guide unchanged. `rg -l '<name>' docs/guides/desktop`, by a
module's, page's or component's name, finds its topic.

- `docs/guides/desktop/renderer.md`: the renderer's layout, React's compiler, motion, the
  fresh-press guard, the lint rules in full, pages found by the build, one writer per stored value,
  the page copy and followed pages, long lists, the source map and `cn()`.
- `docs/guides/desktop/main-process.md`: opening at login, the preload's edges, the native
  helper's commands, a test profile (`ATLAS_HOME`), the desktop's log and timings, crashes and the
  could-not-start window, window guards.
- `docs/guides/desktop/website.md`: the main window in the user's browser.
- `docs/guides/desktop/menu-bar.md`: the tray's menu, the Mac's menu bar and Dock menu.
- `docs/guides/desktop/main-window.md`: the main window as its spec sets it out
  (`.scratch/main-window/spec.md`): the keyboard, the look and its components, the shell (rail,
  ⌘K, toasts), work sections and Make, reaching Atlas, the page frame and page asks, and what Atlas
  keeps for itself.
- `docs/guides/desktop/onboarding.md`: onboarding, its permissions, Let Atlas back in, and a Mac's
  first launch (setting Atlas up on this Mac, which AI it uses).
- `docs/guides/desktop/documents.md`: the Documents page and brief workflows.
- `docs/guides/desktop/calendar.md`: the Calendar, a meeting's page, meeting recording.
- `docs/guides/desktop/connectors.md`: the Connectors page, API and hosted MCP connectors, signing
  in to a connector, the Research shelf, MCP App cards.
- `docs/guides/desktop/settings.md`: Settings and its sections, the Vault's contact details.
- `docs/guides/desktop/memory.md`: the Memory page.
- `docs/guides/desktop/routines.md`: the Routines page, routine cards, routine memory, reusing a
  chat's work, routines Atlas schedules itself.
- `docs/guides/desktop/rolodex.md`: the Rolodex and a person's or a company's page.
- `docs/guides/desktop/trail.md`: the Trail.
- `docs/guides/desktop/dictate.md`: the hotkeys, Voice and keys' microphone, Dictate.
- `docs/guides/desktop/compose.md`: Compose and the capsule.
- `docs/guides/desktop/chat.md`: the Session page, the engine client and chat socket, the chat
  store, corrections, Stop, messages, steps, a chat's question, compaction.
- `docs/guides/desktop/approvals.md`: Approvals, a chat's task progress and task controls, review
  cards, a card's financial lines, cards Atlas proposes in a chat, card decisions and receipts,
  purchases approved with a passkey, campaigns in the Task panel, task to-do lists.
- `docs/guides/desktop/atlas-cards.md`: Atlas cards in full: groups, layout, keys, tag, state pill,
  rule box, settled lines, the work behind them, proactive work's cards and their money.
- `docs/guides/desktop/needs-you.md`: Needs you, stuck cards, the Connect card and its
  waiting row, the Secure Form and a saved login's fill, Home's Today's output, first useful
  discovery.
- `docs/guides/desktop/screen.md`: the Screen, the Cloud computer entry, Take over and Hand back,
  Teach a task.
- `docs/guides/desktop/device-line.md`: the device line and On this Mac, the Mac route, Glances,
  Obsidian, a Device's monitoring.
- `docs/guides/desktop/tests.md`: the test setup, the fakes, long lists in jsdom, render budgets,
  the browser preview.
- `docs/guides/desktop/file-cards.md`: file cards, the side pane, pictures, sharing, Docs,
  published cloud results.

## Keeping this guide

Why a guide holds only rules and a map: `docs/adr/2026-11-14-a-guide-holds-rules-and-a-map.md`.
Where a guide's words go: `CODING_STANDARDS.md`, Definition of done, item 4.
