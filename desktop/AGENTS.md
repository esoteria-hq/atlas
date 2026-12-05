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
- **`src/preload/`**: exposes `window.atlas`, the renderer's only bridge. Each feature is one file
  under `src/preload/edges/`: its members' shape and channels. Main answers them with `answer()`
  and tells a window with `tell()` (`src/main/answer.ts`); how to add a call: `src/preload/edge.ts`.
  Why: `docs/adr/2026-11-14-the-desktop-bridge-is-one-edge-file-per-feature.md`.
  Lint fails Electron's IPC anywhere else in main or the preload (a default or namespace import of
  `electron` included), and in main a `webContents.send(…)` call or a `.send(…)` naming its
  channel as a literal holding ":"; a channel held in a variable, or named without ":", passes.
- **`src/renderer/`** (React): pure UI. A Node or Electron import fails lint or tsc: the lint
  rejects `electron`, `node:*`, `fs`, `path`, `child_process` and `os` (`lint/config.mjs`), and
  the type check fails another Node module (`crypto`, `util`, `events`), as `tsconfig.web.json` leaves Node's
  types out.
- `src/shared/` builds into both main and the renderer and imports neither Node nor Electron
  (lint or tsc fails either, as in the renderer).

New TypeScript follows the `typescript-best-practices` skill (`.claude/skills/`): generated wire
types, no unchecked `as`, kept data narrowed from `unknown`, exhaustive switches.

The native helper's commands are defined in `native/contract.md`; a command is done when the
conformance suite covers it (`tests/native-contract.test.ts` fails a command marked done or
written for the Mac or Windows that the suite never asks for on that platform, and a row of a
command table it can't read).

## The renderer

Each check below names the fix in its error (`docs/adr/2026-11-09-renderer-and-engine-shape-rules.md`,
`docs/adr/2026-11-10-the-renderer-keeps-its-speed-and-look-by-checks.md`). Their detail:
`docs/guides/desktop/renderer.md`.

- `app/<feature>/` owns a feature's views and actions; `store/` holds the window's shared state as
  nanostores, and the owners of what the desktop keeps across restarts as hooks and commands;
  server data flows through `api/` and TanStack Query. Styling is Tailwind v4 plus shadcn/ui in
  `components/ui/`, themed on old Atlas's paper-and-ink tokens in `app/main-window.css`.
- **React's compiler** memoizes every component and hook, so code follows the rules `react-hooks`
  lints for. `tests/react-compiler.ts` (its three test files) fails a renderer file the compiler can't compile,
  naming the fix: most are a `try … finally` or a `throw` inside a `try` in a handler, written
  instead as `await attempt(promise)` (`lib/attempt.ts`) with the cleanup after it. Hand-written
  `useMemo` and `useCallback` fail lint (`memos`): a live object kept for a component's life is
  `useState(() => new …)`, and a function a memoized child needs kept while what's around it
  changes comes from a module-level factory (`openerOf` in `app/session/ReplyWords.tsx`). The
  compiler caches a clock read in render (`new Date()`, which the lint misses) as if time never
  moved, so a time that must move reads `useNow(ms)` (`lib/use-now.ts`).
- **Motion.** No animation plays forever except while Atlas is doing something that moment:
  `tests/motion.test.ts` fails any other, so what waits on the user breathes a few times and then
  holds still.
- **Render budgets.** `tests/renders/window.renders.tsx` counts the main window's commits and
  renders and fails when a count passes `render-budgets.json`;
  `ATLAS_RENDER_BUDGETS=write bun run test tests/renders/window.renders.tsx` writes the counts, so a change that
  redraws more shows in its diff.
- **A key that acts takes only a fresh press**
  (`docs/adr/2026-11-12-a-key-that-acts-takes-only-a-fresh-press.md`, `components/fresh-press-guard.ts`).
  A new multi-line field that sends or acts on a plain Return carries `data-acts-on-return`, and so
  does anything else that takes focus and acts on a plain Return itself;
  `tests/renderer/fresh-press-guard-inventory.test.ts` fails such an element unmarked.
- **Timers.** Every timer is set through `lib/timers.ts` (`after`, `every`, `nextFrame`,
  `whenIdle`, `sleep`, `oneTimer`, `keyedTimers`, `useTimer`); a raw `setTimeout`, `setInterval`,
  `requestAnimationFrame` or `requestIdleCallback` elsewhere fails lint (only the orb's ported
  ticker is exempt).
- **Page folders.** A page folder (one with a `page.ts`) is used by another page only through its
  `index.ts`, which exports what other pages use; reaching into its files fails lint, naming the
  index. A helper a card and a page both use lives outside the page folder.
- **Effects.** An effect synchronises with something outside React; state derived from state is
  computed in render, and a read's answer comes through `useQuery`, not an effect that copies it
  into state (lint: the you-might-not-need-an-effect plugin's state rules and `effect-reads`; each
  exception says why on its line). A page file holds no new effect: `page-effects/no-new-effect`
  fails one holding more than `page-effects.json` counts for it, so an effect belongs in a shared
  hook in `lib`, `store`, `api` or `components`.
- **One look.** A `components/ui` control (Button, Chip, Keycap, Textarea) owns its look; a call
  site's `className` says only where it sits (`ui-looks/layout-only`). A raw `<button>`, `<a>`,
  button `<input>`, `<textarea>` or element with role button given a shape and a surface is Button
  or Textarea, or says what else it is with `data-raw` or a role such as tab or radio
  (`ui-looks/raw-control`). A look several screens share becomes a variant or size on the
  component; a look one feature alone has is that feature's own component.
  `scripts/check-tokens.mjs` (part of `bun run lint`) fails a corner `rounded-[Npx]` off the
  theme's scale (4, 6, 10, 14, 16, 18), a raw type size the theme already names (`text-[12px]` is
  `text-faint`; `text-[13px]` passes), and a shadow outside the theme's own (an outline
  `shadow-[0_0_0_1px…]`, a `--shadow-*` not among its nine, a px shadow that isn't inset).
- Icons are old Atlas's set (`components/icon.tsx`), never lucide or an emoji. Lint fails an import
  of another icon set (`icons/no-restricted-imports`).
- **Pages are found by the build** (`docs/adr/2026-11-08-main-window-pages-are-found-by-the-build.md`):
  a folder's `page.ts` exports `pages` and adds the same ids to `Places` (`shell/nav.ts`). tsc
  fails an id in `pages` missing from `Places`; an id in `Places` with no entry in `pages` passes
  tsc and fails only `tests/skills/test_ui_map.py::test_every_link_opens_a_page_or_settings_section_that_exists`
  (each line reads `id: typeof pages.id;`). `app/window-pages.ts` fails at load when a file exports no
  `pages`, a page has no view or two folders draw one place. A new page edits no list of places or
  views; the ADR's last paragraph lists the shared files it edits to join the rail or Search, name
  its crumb, light a rail item, be a takeover, come back after a reload or read ahead.
- **One writer per stored value** (`docs/adr/2026-11-09-one-writer-per-stored-value.md`). Every
  value the desktop keeps across restarts has one owner module, which alone reads and writes it;
  everything else uses that owner's hook and commands. `stored-values.json` lists each key, where
  it is kept and its owner. The lint refuses `localStorage`, `sessionStorage` and `indexedDB`
  anywhere else, and `tests/stored-values.test.ts` fails a key named outside its owner or claimed
  by two. A caller names what it wants, never a key. A new value adds its module and its entry; a
  changed key or stored format is read from the old one once, with a test, so users keep what they
  had.

## Pages and their data

- Every page reads through `api/` as TanStack Query hooks over `api/sources.ts`, one function per
  read, its view model beside its hooks. Who serves each read is one map, `api/source-map.ts`, and
  type checking holds every member in one group (`EveryMemberInOneGroup`). When a page's backend
  exists, its group gets an engine server and the page doesn't change. A failed read isn't retried
  on a timer: the page says so with Try again.
- Pages open with data, never grey lines, when the window has any
  (`docs/adr/2026-10-24-the-desktop-keeps-a-page-copy.md`).
  A page's first reads are `queryOptions` factories beside their hooks that spread `kept`
  (`api/page-copy.ts`), or `followed(page, every)` for a followed page (GLOSSARY). A new page adds
  its first reads to `app/page-reads.ts`, made with its factory; a read holding a file's bytes, an
  email, a Find's answers or the Vault's entries isn't `kept`, only read ahead.
- Pages keep old Atlas's frame (`components/page.tsx`: `Page`, `Section`, `Tabs`, `Empty`, and
  `Skeleton`, never a spinner or a zero).
- A new theme token of the kinds `cn()` (`lib/utils.ts`) knows (sizes, corners, shadows) is added
  to its list too, or tailwind-merge drops it beside a colour.
- A page whose data the engine starts serving is seeded in the browser preview (`preview/world.ts`).

## Words the user reads

- **User-facing words.** Nothing a user reads names the server's insides: a key file or a key's
  name, a server path, a stack trace, an HTTP code, the model's company. A message for the user
  says what happened and what they or Esoteria can do; the server's detail goes to the log beside
  it. `scripts/check_changes.py` fails a change that adds such words to the desktop's screens or
  the engine's API, store, connections or approvals (`scripts/user_facing_words.py`); a quotation
  carries `allow-word: internals`.
- `tests/copy-rules.test.ts` holds every renderer file to old Atlas's copy rules (no em dash, no
  spaced hyphen for one, "…", no emoji).

## Cards

Three rules every card keeps, each in one place and held by a test:

- The top line names what the card is and where it came from. `CardHead` builds it for every card:
  the icon, the kind word (a `KindWord`, never ""), and outside a chat where it came from;
  `tests/renderer/card-top-line.test.tsx` fails a top line that is a lone icon.
- The pill says one thing. `pillSays` (`components/card-state.tsx`) decides it for every card, row
  and receipt; `tests/renderer/card-pill.test.tsx` runs every state against every category.
- Words a user reads never name the server's insides (User-facing words, above).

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

Bun installs the packages from `bun.lock` and runs `package.json`'s scripts; Node runs what they
start (`docs/adr/2026-11-21-the-desktop-installs-and-runs-its-scripts-with-bun.md`). The one Bun is
pinned in `scripts/install-bun.mjs`, which installs it. Bun runs no package's install script except
those `trustedDependencies` names, and it names none: add a package there only when the app or a
check fails without its script.

`bun run lint` runs `bun lint`, configured by `.oxlintrc.json`, which `lint/config.mjs` writes from
the desktop's data (`bun run lint:config`; the lint fails a stale one). Every built-in rule is on
except those `lint/left-off.mjs` names, each with why; a rule goes on once what it finds is fixed.
The desktop's own rules are plugins beside it (`lint/page-effects.mjs`, `lint/ui-looks.mjs`,
`lint/you-might-not-need-an-effect.mjs`, react-you-might-not-need-an-effect's rules copied in,
`lint/restricted-syntax.mjs`, `lint/hidden-consoles.mjs`), and `tests/lint-rules.test.ts` holds
each to its mistake. `hidden-consoles` fails a process main starts without `windowsHide: true`,
which on Windows opens a console window over Atlas.

`bun run typecheck` runs `bun check -b`, TypeScript 7's checker over the three projects
`tsconfig.json` references (node, web, renderer-tests). They are composite, so each lists every
file its program reaches: an import of a file a project doesn't list fails (TS6307), naming the
file to add to that project's `include`.

## Tests

`bun run test` runs `tests/` under `bun test` (`scripts/test.mjs`): files written to Vitest's API,
in shuffled order with its seed printed (`--seed=<n>` repeats one), each file's modules fresh;
`scripts/check` runs it too. `.test.ts` runs without a DOM, `.test.tsx` in jsdom with React's
compiler, and `.renders.tsx` in jsdom behind a counter of React's commits. `bun test` runs on
JavaScriptCore and Bun's runtime, the app's main process on Electron's Node: a main-process test
must not lean on what only Node does (the order `readdir` lists a folder in, an error's words). One file: `bun run --cwd desktop test <file>`. Detail: `docs/guides/desktop/tests.md`.

- Main-process logic is tested through fakes of every port it drives (`tests/main/`).
- The main window is tested whole: `openMainWindow` (`tests/renderer/open-main-window.tsx`) renders
  the real `MainWindow` with a fake `window.atlas` and a fake engine, and tests click and read what
  the user would, by role and words.
- Chat is tested by rendering the real `MainWindow` against `tests/renderer/fake-engine.ts`: let the
  engine act inside `act` (`engineDoes`) and assert what the user sees, by role and text. The fake
  answers through `handlers`, one small handler per contract method, typed so that it won't
  typecheck until a method the contract gains has one.
- Renderer tests hold on a loaded machine by rules in the shared setup, not by a timeout raised per
  test. Every wait gives up after three seconds: Testing Library's `findBy…` and `waitFor`, and
  `eventually` (`tests/renderer/eventually.ts`), which stands in for vitest's `vi.waitFor` (lint
  refuses `vi.waitFor` in a `.tsx` test). A wait passes its own `timeout` only when what it waits on
  comes less often than that, and says why.
- A `waitFor`'s callback reads at once (`getBy…`), never waits itself. A test about "today" sets the
  clock (`vi.setSystemTime`) instead of reading the real one.
- user-event hangs under fake timers, so a test that types fakes only the date
  (`vi.useFakeTimers({ toFake: ["Date"] })`), and only a test that doesn't type fakes the clock.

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

A topic's detail goes in its file, never here; a new topic is a new file in `docs/guides/desktop/`
with a line in the map. `scripts/check_docs.py` fails a topic file no guide names and a pointer
outside `.scratch/` to one that doesn't exist. This guide and each topic file are capped at 10,000
words (`scripts/check_changes.py`); a topic file past it splits by topic. Why a guide holds only
rules and a map: `docs/adr/2026-11-14-a-guide-holds-rules-and-a-map.md`. Where a guide's words go:
`CODING_STANDARDS.md`, Definition of done, item 4.
