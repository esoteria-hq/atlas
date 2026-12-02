# Tests

The desktop's tests: how `bun test` runs them, the whole main window, the fake engine, long lists in jsdom, render budgets, renderer tests under load and the browser preview. Moved from `desktop/AGENTS.md`.

`bun run test` (`scripts/test.mjs`, under `bun test`) runs `tests/`; `scripts/check`
runs it too. `.test.ts` runs in node,
`.renders.tsx` in jsdom behind a counter of React's commits (the render counts, below) and
`.test.tsx` in jsdom (`tests/renderer/dom-setup.ts`: jest-dom matchers, no canvas, the layout
stubs Radix's menus and dialogs need, and storage and the sign-in verdict reset between tests);
renderer tests typecheck under `tsconfig.renderer-tests.json`.

- Main-process logic is tested through fakes of every port it drives (`tests/main/`).

- Tests never download Electron: in Node the `electron` package is the binary's path, which
  `tests/bun-setup.ts` gives so the package doesn't fetch the binary (`tests/main/electron-binary.test.ts`).

- The main window is tested whole: `openMainWindow` in `tests/renderer/open-main-window.tsx`
  (`sources`, `served`, `build`, `engine`, `server`, `platform`) renders the real `MainWindow`
  with a fake `window.atlas` (`tests/renderer/fake-bridge.ts`, which the browser preview stands
  on too) and a fake engine, its sources the tests' column of `api/source-map.ts` (the fake engine where the
  engine serves, the meetings and reminders empty), `served` another server for a group
  (`{ meetings: "engine" }` for the calendar), `build: "dev"` the window as `bun run dev` opens
  it, and the data a test gives over all of it (a test that gives `routines` or `documents`
  serves that whole group, the rest of it empty: `FakeRoutines`, `FakeDocuments`); tests click
  and read what the user would, by role and words (`statuses()` for what every status, a toast
  included, says). What the engine serves comes from the fake engine unless a test gives its own:
  the Rolodex's pages are `engine.rolodexPages` (`tests/renderer/fake-rolodex-pages.ts`: `add` a
  page made with `entryOf` and `pageOf`, or `fromRows` people seeded as `PersonSeed`s as their
  pages (`pageFromRow`: their addresses the handles and emails), `sources` for source notes,
  `changes` for History and `touchedSince` for the undos it refuses, every undo in `undone`, every
  page asked in `opened`, every list read's params in `asked`, `firstFill`, `withinReach`, `openDeals` and
  `failing`; each entry's `shown_on`, the list's order and counts worked out as the engine does,
  `shownOn`); the people other
  pages name (the Calendar, a meeting's people, ⌘K) are those same pages' people. A CSV upload is
  `engine.rolodex` (`tests/renderer/fake-rolodex.ts`: each CSV uploaded in `uploads`, answered
  with `csvRead` or refused with `csvRefusal`'s words; `engine.rolodexChanged()` sends
  rolodex.changed); LinkedIn's file is `engine.linkedIn` (`tests/renderer/fake-linkedin.ts`:
  each part in `uploads`, answered with `read` or every row counted added, refused with
  `refusal`'s words, the last `file`), and `tests/renderer/rolodex-week.ts` is the spec's example
  week as seeds (`row`, `WEEK`, `PRIYA`, `seconds`). `tests/renderer/fake-people.ts` stands behind a
  people list given as view models, and the reminders the user sets
  (`reminderSources`). `tests/renderer/fake-documents.ts` stands behind the documents sources the way
  the fake engine stands behind chat (`new FakeDocuments(docs, now).sources`, `fake.reads`,
  `fake.failing`). `tests/renderer/fake-grants.ts`'s `FakeComputer` is the computer's
  permissions and onboarding behind window.atlas (`openMainWindow({ computer })`; onboarded with
  everything allowed when not given). `signIn.verdict` is what main's sign-in check answers, and
  `engine.refusing = true` turns every new socket away, as a server that's down or refuses the
  token does. `tests/copy-rules.test.ts` holds every
  renderer file to old Atlas's copy rules (no em dash, no spaced hyphen for one, "…", no emoji).

- Chat is tested by rendering the real `MainWindow` against
  `tests/renderer/fake-engine.ts` (its sockets: `fake-socket.ts`; its runs: `fake-run.ts`; its
  stored sessions, session.list and session.search: `fake-stored-sessions.ts`; the
  user's connections and keys, and the public research sources and feeds:
  `fake-connections-engine.ts`, which it builds on through `fake-stackless-engine.ts`, Atlas's own
  service: the Atlas balance, Atlas mailboxes and the business address; its tasks, executions and routines:
  `fake-task-engine.ts`, reading them through `fake-task-reads.ts`; the files sent with messages:
  `fake-message-files.ts`; the approval cards, their reads and how each kind ends:
  `fake-approval-cards-engine.ts`, which it builds on, so its cards, reads and settles are the
  engine's own, every card it sends carrying the outcome the engine would decide
  (`fake-card-outcome.ts`, from the card and what it kept: `kept`, `expire`, `cancelByNewMessage`,
  `savedToDrafts`; `sendsOutcome = false` for an older engine), held to the engine's own answers by
  `tests/api/card_outcome_examples.json` (written by `scripts/card_outcome_examples.py`;
  `card-outcome-examples.test.ts`), and its refusals in the engine's words (`CARD_REFUSALS`); Not now, Dismiss and Bring back: `fake-card-attention.ts`; every stuck card's fix
  and a chat's Connect cards: `fake-stuck-fixes.ts`; the work behind Atlas cards, seeded:
  `fake-atlas-work.ts`; a built-in brief's Run it now: `fake-brief-run-now.ts`; taking over and
  handing back the cloud computer: `fake-screen-handlers.ts`), a
  `/ws` peer typed by the
  generated contract that stores sessions as the engine does (`engine.seed(...)` for sessions
  from before) and replays what a dropped socket missed (`engine.drop()`, `engine.restart()`):
  `openSessionPage(engine)` in `tests/renderer/open-session.tsx` opens the main window and goes
  to the session, then `await engine.nextRun()` and drive `run.delta()`, `run.toolStart()`,
  `run.toolWaiting(callId, wait)` (null: over), `run.toolComplete()`, `run.compacting()`,
  `run.compacted(through)` (or `engine.compact(id, through)` for a stored session),
  `run.complete()`, `run.fail()` or `run.stop()` (which `session.interrupt` calls, as the engine
  stops at once). A submit while a run is going is a correction the run takes in at once
  (`run.corrections`; `run.correctedElsewhere(text)` for another computer's;
  `engine.correctionRefusal` refuses them). A message sent again under its id answers as it
  first did (`engine.sentMessages`, which also answers `prompt.status`). Let the engine act inside `act` (`engineDoes`) and assert what the user sees,
  by role and text. An edit's run names the message
  it replaced (`run.replacing`); the fake drops it and what followed from what it stores.
  The fake answers through `handlers`, one small handler per contract method, typed so that it
  won't typecheck until a method the contract gains has one.

- user-event hangs under fake timers (Testing Library waits on a real timer it only
  advances for Jest), so a test that types fakes only the date
  (`vi.useFakeTimers({ toFake: ["Date"] })`), and only a test that doesn't type fakes the clock.

Long lists in jsdom: `tests/renderer/fake-layout.ts` lays the page out (600px, 60px parts) for a
long list's tests (`drawnRows()`, `scrollPageTo(y)`; `long-lists.test.tsx`); `heightOf` makes a part as tall as
its content says and `stack` lays a container drawn whole (a short chat's log) one child under
another (`long-chat.test.tsx`); `fitted` makes the fake page as tall as what it shows and stops a
scroll at its end, as a browser does, which a test that scrolls relative to the end needs. It also
gives jsdom the `moveBefore` the app's Chromium has, which Legend List puts its rows in order with:
a row moved keeps its focus, so a test typing in one doesn't lose its keys to the page.

Render budgets (`tests/renders/window.renders.tsx`, adapted from T3 Code's render metrics): the
main window, on a fake clock and an engine that follows every page, counts React's commits and
component renders (`render-counter.ts`, which loads before React) while it moves between pages,
takes typing and streams a reply, and fails when a count passes `render-budgets.json`.
`ATLAS_RENDER_BUDGETS=write bun run test tests/renders/window.renders.tsx` writes the counts, so a change that
redraws more shows in its diff; a run counts the same every time. The scenarios press and type with
`fireEvent` inside `act`: user-event waits on a timer only Jest's fake clock runs.

Renderer tests hold on a loaded machine (several worktrees' suites at once) by rules in the
shared setup, not by a timeout raised per test:

- Each file starts in a fresh process, so before its first test the setup loads every lazy page
  and goes over the window once (`tests/renderer/warm-up.tsx`); no test runs the window's code
  cold, which took two to five times as long.

- Every wait gives up after three seconds, not one: Testing Library's `findBy…` and `waitFor`
  (`configure` in `dom-setup.ts`), and `eventually` (`tests/renderer/eventually.ts`), which
  stands in for vitest's `vi.waitFor` (lint refuses `vi.waitFor` in a `.tsx` test). The window
  reads much of what it shows again every second, and under load that read lands after a
  one-second wait. A wait passes its own `timeout` only when what it waits on comes less often
  than that, and says why.

A `waitFor`'s callback reads at once (`getBy…`), never waits itself: a `findBy…` inside it keeps
looking in a card that was drawn anew for as long as the outer wait lasts. A test about "today"
sets the clock (`vi.setSystemTime`) instead of reading the real one.

The browser preview (`preview/`, its README): `bun run preview` serves the real main window over
the fake engine and the fake bridge, seeded with a sample world (`preview/world.ts`: a card of
every kind, a routine's question, a durable task, files, the chats; the rest is `api/sample*.ts`),
and `?scene=` opens onboarding, the takeovers, the quiet bars, an update or an empty stack. It is
typechecked with the renderer tests, `tests/renderer/preview-world.test.tsx` holds its world to
every card kind, and `scripts/check desktop` builds it (`bun run preview:build`); never packaged.
A page whose data the engine starts serving is seeded there.

Gotcha: electron-vite 5 supports Vite up to 7, so `vite` and `@vitejs/plugin-react` are pinned
to the majors it accepts.
