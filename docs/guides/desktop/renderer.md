# The renderer

How the renderer is laid out and held: React's compiler, motion, the fresh-press guard, the four lint rules, pages found by the build, one writer per stored value, the page copy and followed pages, long lists, where data comes from and `cn()`. Moved from `desktop/AGENTS.md`, which keeps the rules every desktop change needs.

- **`src/renderer/`** (React): pure UI. The lint rejects Node and Electron imports
  (`lint/config.mjs`); `tsconfig.web.json` only leaves Node's types out.

Renderer layout: `app/<feature>/` owns a feature's views and actions; `store/` holds the window's
shared state as nanostores, and the owners of what the desktop keeps across restarts as hooks and
commands (One writer per stored value, below); server data flows through `api/` and TanStack Query. Styling is Tailwind
v4 plus shadcn/ui in `components/ui/` (new-york-v4, copied from the registry), themed on old
Atlas's paper-and-ink tokens in `app/main-window.css`; shadcn code imports through `@renderer/…`.
The renderer is built with React's compiler (`renderer-react.ts`, shared by the app, the
preview and the renderer's tests), which memoizes every component and hook, so code
follows the rules `react-hooks` lints for. It caches a clock read in render (`new Date()`, which
`react/purity` fails) as if time never moved, so a time that must move reads `useNow(ms)`
(`lib/use-now.ts`, left out of the compiler). A component or hook the compiler can't compile is
left out without a build error and redraws more, so `tests/react-compiler.ts` compiles every
renderer file and fails each refusal, naming the fix: most are a `try … finally` or a `throw`
inside a `try` in a handler, written instead as `await attempt(promise)` (`lib/attempt.ts`) with
the cleanup after it. Hand-written `useMemo` and `useCallback` fail lint (`memos`); the compiler
caches values only to save work, so a live object kept for a component's life (a microphone) is
`useState(() => new …)`, and a function a memoized child needs kept while what's around it changes
comes from a module-level factory (`openerOf` in `app/session/ReplyWords.tsx`). How much the main
window redraws is held to budgets. No animation plays forever except while Atlas
is doing something that moment (Compose's dots, the mic opening, the capsule at work, the Cloud
computer entry's dot while Atlas is on the computer):
`tests/motion.test.ts` fails any other, so what waits on the user (a lit card's dot light, the
working words, the capsule's answer) breathes a few times and then holds still, as T3 Code
allows no animation that keeps the screen drawing.
A key that acts takes only a fresh press (`docs/adr/2026-11-12-a-key-that-acts-takes-only-a-fresh-press.md`):
`components/fresh-press-guard.ts`, put on the window by the main window, the capsule and a Canvas
(`tests/renderer/fresh-press-guard-inventory.test.ts` holds that list), refuses before anything
hears them a held Return's repeats on a control that acts (button, link, menu item, option,
switch, checkbox), in a one-line field and in a field marked with its `actsOnReturn` (PromptField,
the meeting write-up box, a draft's words); a held ⌘ or Ctrl+Return anywhere; a held Return's
repeats landing elsewhere than where it went down; and a held Space's repeats on a control that
acts, or a Space let go on a key it did not go down on. Everything else passes: a held Return or
Shift+Return types new lines in a text area or a document (Shift+Return in a marked field too), a
held Space types, pages or moves a slider, other keys repeat, and the Screen taken over forwards
every key on every platform (`screen-view.ts` marks it `data-keys-pass`;
`tests/renderer/fresh-press-guard.test.tsx`, `screen-take-over-keys.test.tsx`). A new multi-line
field that sends or acts on a plain Return spreads `actsOnReturn`, and so does anything else
that takes focus and acts on a plain Return itself (the Connectors tile presses its key): the
inventory reads a key handler through a name imported from another file too
(`tests/renderer/return-reach.ts`), and fails on such an element unmarked.
Four lint rules hold the renderer's shape, each error naming the fix (`docs/adr/2026-11-09-renderer-and-engine-shape-rules.md`; the one-look rule, the memo rule, the compiler, motion and render-budget checks: `docs/adr/2026-11-10-the-renderer-keeps-its-speed-and-look-by-checks.md`):

- **Timers:** every timer is set through `lib/timers.ts` (`after`, `every`, `nextFrame`, `whenIdle`, `sleep`, `oneTimer`, `keyedTimers`, `useTimer`), which hands back the cancel an effect returns and runs on vitest's fake clock; a raw `setTimeout`, `setInterval`, `requestAnimationFrame` or `requestIdleCallback` elsewhere fails (only the orb's ported ticker is exempt).

- **Page folders:** a page folder (one with a `page.ts`) is used by another page only through its `index.ts`, which exports what other pages use; reaching into its files fails, naming the index. A helper a card and a page both use lives outside the page folder (the side pane's `pane-toggle.ts`), since the index also brings the page in.

- **Effects:** an effect synchronises with something outside React; state derived from state is computed in render, and a read's answer comes through `useQuery`, not an effect that copies it into state (the you-might-not-need-an-effect plugin's state rules and `effect-reads`; each exception says why on its line).

- **One look:** a `components/ui` control (Button, Chip, Keycap, Textarea) owns its look; a call site's `className` says only where it sits (width, margin, position, its flex or grid place, hidden), the list `LAYOUT_UTILITIES` in `lint/ui-looks.mjs` (`ui-looks/layout-only`). A look several screens share becomes a variant or size on the component (and in `paper.css`) with a comment naming its job; a look one feature alone has is that feature's own component. Radii have names for their jobs: `rounded-sheet` (the page, a dialog, a list of rows), `rounded-inset` (what sits inside a card), `rounded-paper` and `rounded-paper-2`. A raw `<button>`, `<a>`, button `<input>`, `<textarea>` or any element with role button may carry layout, text, and a focus, press or state (`aria-*:`, `data-*:`) treatment; given a shape and a surface (rounded or padded, with a fill, edge, shadow or ring, at rest or on hover) it is Button or Textarea, or says what else it is with `data-raw` (`RAW_KINDS`: row, tab, chip, tile, word, editor, field) or a role such as tab or radio (`ui-looks/raw-control`). Named sizes: `text-lead` (the line under a page's title), `text-page-narrow`; spacing `sheet` (18px, the room inside a sheet's edge).

In every desktop file, tests included, dates and numbers are written in a language the code names,
never the computer's: US English (`Wed, Oct 15`, `1,000`) unless a place means another (`"en-GB"`
for a plan's dates). A `toLocaleString`, `toLocaleDateString`, `toLocaleTimeString` or `Intl`
format with no language, `undefined` or `[]` fails lint (`locales/no-restricted-syntax`), so an
English (India) Mac shows what CI's tests expect. The desktop's tests run on UTC's clock, as CI
does (`vitest.config.ts`); a test about a zone sets its own `TZ`.

`app/App.tsx` loads each window's code lazily, so the capsule window never loads Tailwind or the pages
and the main window never loads the capsule. The window's pages are found by the build
(`docs/adr/2026-11-08-main-window-pages-are-found-by-the-build.md`): a folder's `page.ts` exports
`pages`, each place it draws with its view and how it loads, and adds the same ids to `Places`
(`shell/nav.ts`, by `declare module`), whose keys are `Section`; tsc fails an id on one side only
or a place that isn't a page, and the UI map test one given another id's page.
`app/window-pages.ts` collects every `page.ts` with `import.meta.glob`, failing at load with the fix
named when a file exports no `pages`, a page has no view or two folders draw one place. A new page
edits no list of places or views. It edits a shared file only to join the rail or Search, name its
crumb, light a rail item, be a takeover, come back after a reload or read ahead; the ADR's last
paragraph lists where each goes. Home, Approvals, the session and the takeovers load
`first-chunk` (their `page.ts` imports the view); every other page is `lazy`, a `lazyPage`
(`app/lazy-page.ts`): the rail's pages and a person's load right after the first frame, the rest
while the window is idle, and the Screen's noVNC loads when a Screen is first drawn. A page
clicked before its code loaded draws nothing for 300 ms, the least React holds a Suspense
fallback.
`scripts/perf-probe.mjs` measures startup, idle CPU, composer keystrokes and the bundle of a build.

**One writer per stored value** (`docs/adr/2026-11-09-one-writer-per-stored-value.md`). Every
value the desktop keeps across restarts (the rail's fold, the side pane's width, seen sessions,
card drafts, a half-written routine, a dismissed banner, the page copy, main's files and folders
in `~/.atlas`) has one owner module, which alone reads and writes it; everything else uses that
owner's hook and commands (`useRailFold`, `useHealthLineDismissed`, `rememberGreeted`…).
`stored-values.json` lists each key, where it is kept and its owner. In the renderer an owner
lives in `store/`, except the page copy's shelf (`api/page-copy-shelf.ts`, beside the reads it
copies) and the website's `window.atlas` (`web/bridge.ts`, standing in for main); an owner that
keeps a plain string uses `store/kept.ts`, which only owners import. The lint refuses
`localStorage`, `sessionStorage` and `indexedDB` anywhere else, on any object, naming the owners,
and `tests/stored-values.test.ts` fails a key named outside its owner or claimed by two, and an
owner that writes a key not listed as its own or hands out the storage itself. A caller names
what it wants (a Profile and a routine), never a key. A new value adds its module and its entry;
a changed key or stored format is read from the old one once, with a test, so users keep what
they had.

**Routine suggestion drafts.** **Change it first** opens on the suggestion's words and cadence
unless the user has unsaved changes to that suggestion. **Cancel** keeps those words in its own
draft slot and creates no routine. Reopening, including after reload, never reads the words.
The form can reuse the suggestion's own preview or a matching read still in the window's query
cache, but not a reading with a problem or a one-off time that has passed. The cache does not go
into the page copy. If the form has no usable preview, changing the words or pressing **Read it
again** asks Atlas to read.

Pages open with data, never grey lines, when the window has any
(`docs/adr/2026-10-24-the-desktop-keeps-a-page-copy.md`). A page's first reads are written as
`queryOptions` factories beside their hooks (`rolodexListQuery`, `meetingsQuery`…) and spread
`kept` (`api/page-copy.ts`): kept reads go into the page copy in IndexedDB, restored before the
window's first frame, and are held for the window's life. Sign-out and a Forget empty the copy
(`forgetPageCopy`, `emptyPageCopy`), which has main delete IndexedDB's files
(`window.atlas.pageCopy.erase`): IndexedDB keeps a cleared record's words in them until it
compacts. A read of a followed page
spreads `followed(page, every)` instead of `kept` and its timer (`api/followed-pages.ts`): kept the
same way, and once the engine names its page in `pages.changed` on this connection, not read again
until it names it again, neither when its page opens nor on its timer; an engine from before it
names none, and those reads keep their five seconds and timers. A naming reads again only what a
page has asked for: a read restored from the copy that no page has asked for yet has no read to
read it by (`readable`, `api/read-again.ts`), so it is marked stale and waits for its page. Followed: `cards`, `documents`,
`connections`, `money`, `routines` (its 4 s / 5 min timer until followed), `upcoming` (Routines'
Coming up: the meetings Atlas keeps for the days ahead, the brief settings and the routines),
`rolodex` (`peopleQuery`, `rolodexListQuery` without words), `calendar` (`meetingsQuery` inside
the current month; other months keep 30 s) and `trail` (`trailQuery` without words,
`homeResultsQuery`); the engine also names `chats`, which the rail's session list (a nanostore,
not a query) reads again on. Two stores keep their list in the copy as a query no page reads, written as it changes and
opened from until Atlas first answers: the cards (`approvalListQuery`) and the rail's chats
(`chatListQuery`), which a deleted chat leaves at once, as a decided card leaves the cards
(`keepNow` writes the shorter list at once, not a second on). Needs you says cards from the copy
may be out of date once Atlas hasn't sent the list for 5 s. A
Routines run row whose words came cut reads the rest when it opens (`useRunWords`)
(`docs/adr/2026-11-10-the-engine-tells-the-desktop-what-changed.md`). `app/page-reads.ts` lists each page's
first reads, read ahead while the window is idle once Atlas answers and as the pointer or the
keyboard comes to a rail item, or the pointer over a Rolodex row. A read asked before the window's
socket first opens waits for it, however many dials that takes, and is refused only once it hasn't
opened in 10 s or the user signs out (`FIRST_OPEN_MS`, `shared/first-open.ts`): the website's first
sockets are often turned away while the server sets the user's Atlas up or restarts its engine. A
press held so says Connecting to Atlas in the top bar at once (`useShownReach`). What was asked on a page (`keptAsksQuery`) and what Atlas suggested
for it are kept; the suggestions under the page and a digest of its words, the page's last shown
at once for any words and asked again after the page stays open a moment, one answer a page. A new page adds its first reads there, made with its factory; a
read holding a file's bytes, an email, a Find's answers or the Vault's entries isn't `kept`, only
read ahead (`api/vault-reads.ts`). A copy belongs to the sign-in, and each read in it to its
shape: a digest of the type its read returns, written out in full, under its key's fixed start
(`api/copy-shapes.json`, made by `bun scripts/copy-shapes.ts`; desktop-static fails while it isn't
current). An app update keeps every read whose shape it left as it was and drops the rest
unread; a kept read whose key starts with no fixed words, or whose key it can't find in the options
or in what they spread (`{ ...fooQuery(x), ...kept }`), fails the scanner. A chat's newest page is
kept too (`api/chat-pages.ts`; its newest 20 turns, `NEWEST_TURNS`): the chat store writes it on each load and opens a chat with it
when it wasn't left open in this window, `readChatsAhead` reads the ten newest chats' pages while
the window is idle, only the 20 chats read last keep a page (`KEPT_CHAT_PAGES`), and deleting a
chat lets its page go, which drops it from the shelf (a kept read removed from the window leaves
the copy). Sign out (`forgetPageCopy`) deletes the copy. The
website keeps none.

A list of more than `LONG_LIST` (60) rows draws only what is in view and a few spare
(`components/long-list.tsx`, Legend List sharing the page's scrollbar): the page hands its rows over as
parts, each drawing its share of its sheet (`SheetSlice`). Home and End reach its ends, `inView`
scrolls to a part a notice or link names, and a pinned heading is pushed up at its group's end. At 60
or fewer a list draws every row. Needs you over 60 draws its groups as one long list
(`app/needs/NeedsLong.tsx`, a notice's card scrolled to and drawn); What Atlas did over 60 records,
`app/trail/TrailLong.tsx`, Show earlier ending the list; Documents over 60 rows below its tabs,
`app/documents/DocumentsLong.tsx`. A part named in `keep` stays drawn however far the list
scrolls (Needs you's open card, so what the user began in it stays). To a screen reader a long list
is one list (`role="list"`) of the parts `isRow` names, each drawn through `ListItem` saying where
it stands among them all (`aria-posinset`, `aria-setsize`); a row component draws `ListItem`, not
`li`. A list that grows long under the user (`KeepsPlace`, rows keyed with `listKey`) opens at the
row they were reading, where it sat on screen; the part holding focus stays drawn until focus
leaves the list. A long list holds the part the user reads in place when parts are put in or
grow above it (Legend List's `maintainVisibleContentPosition`, data and size), as the page's scroll
anchoring does for a list drawn whole. A chat over 60 messages draws through `app/session/LongChat.tsx`: it opens at its end and
follows it while the user reads there (one rule, `AT_END`), holds their place when earlier messages
load, and has the earlier-messages key as its header and the plan and asks as its footer. It always
draws the newest message, the one being edited, any the user pressed or typed in, and every message
with a card still waiting, so the voice and the lit card reach it. A chat that grows past 60 opens
its long list on the message the user was reading, found by its id. Its messages stay `article`s
in the one log, each saying where it stands (`usePlace`). A long log isn't live
(`aria-live="off"`); `Announcer` says Atlas's new words.

- Data: every page reads through `api/` as TanStack Query hooks over `api/sources.ts`, one
  function per read, its view model beside its hooks (`api/documents.ts`). Calendar and meetings
  use `liveMeetingSources` in every build, with meeting creation, capture, transcripts and Page
  ask; their reads refresh every 30 seconds and on bridge capture state. Who serves each read is
  one map, `api/source-map.ts`: the reads fall into groups (the Rolodex, the connectors, meetings,
  the account, files, routines, documents, reminders, ...), each with the servers it has (the
  engine over the window's socket, the samples in `api/sample.ts` and its `sample-*.ts`, nothing
  in `api/empty.ts`), and `SERVED` says which serves each group in a packaged build, under
  `bun run dev` and in the tests' window; `sourcesFor` assembles the sources from it, and the type
  allows only a server the group has. A packaged build reads the engine, or nothing where no
  backend exists yet (the reminders), so a page shows its empty state and never invented people,
  and `backs` hides the controls that could only fail there (proactivity's Documents and Remind
  me). `bun run dev` reads the samples' account, files and reminders, so those pages work with no
  engine, and the engine's everything else, its user and month line too: a sample name or total
  beside real cards misleads. The preview is `dev` with the samples' meetings, routines and
  documents (`preview/sources.ts`). Every member is in one group, which type checking holds
  (`EveryMemberInOneGroup`) and `tests/renderer/source-map.test.tsx` checks of each server.
  When a page's backend exists, its group gets an engine server and the map says so, and the
  page doesn't change. Such a source
  reads again on its profile event and whenever the connection opens (`readPeopleAgainOnChange`). A failed read isn't retried on a timer: the page says so with Try
  again, and every failed read reads again whenever Atlas answers (the first time too, since a
  read the engine serves fails while the socket is still opening).

- `cn()` (`lib/utils.ts`) merges classes knowing the theme's sizes, corners and shadows; a new
  theme token of those kinds is added to its list too, or tailwind-merge drops it beside a colour.
