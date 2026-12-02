# Page folders, timers and the engine's clock are held by lints

Status: accepted (2026-11-09).

Three habits that prose alone held are now lint errors, each naming the fix:

- **Page folders are a boundary.** A file in a page folder (one with a `page.ts`) uses another
  page only through that page's `index.ts`; the lint refuses `../<page>/<file>` and
  `@renderer/app/<page>/<file>`, and finds the page folders from disk, so a new page needs no list.
  Code outside page folders (the shell, cards, components, the side pane) is not yet held to it.
- **Renderer timers go through `lib/timers.ts`.** A raw `setTimeout`, `setInterval`,
  `requestAnimationFrame` or `requestIdleCallback` (or its cancel) fails outside the helper and
  the orb's ported ticker. Each helper hands back the cancel an effect returns and reads the
  browser's timer when it runs, so vitest's fake clock drives it.
- **The engine reads the time from its clock.** Ruff's TID251 refuses `time.time`, `time.sleep`,
  `asyncio.sleep`, `datetime.now`/`utcnow`/`today` and `date.today` in `atlas/`. Only the clocks
  themselves, where the real time enters as a default a caller replaces, are exempt as whole files
  (`pyproject.toml`); every other real-clock read carries `# noqa: TID251 - <why>` on its line.

## Considered options

- **Whole-file exemptions for every engine file that read the real clock.** One list, but a new
  clock read in a listed file went unchecked and nothing removed a file once fixed. A line's
  exemption is flagged by RUF100 as soon as its read goes.
- **A page's files importing each other's freely, cycles caught by a cycle checker.** An index
  says what a page offers, and a page's insides can move without touching its users. The cost:
  an index re-exports the page's view too, so a helper that a card and a page both use belongs
  outside the page folder, or importing it through the index pulls in the page and can make a
  cycle (the side pane's toggle moved to `app/side-pane/` for this).

## Consequences

- Moving a page boundary, or exempting a file from the timers or clock rule, changes
  `desktop/lint/config.mjs` or `pyproject.toml` and says why there.
- `desktop/tests/lint-rules.test.ts` and `tests/test_engine_clock_rule.py` lint probes with the
  real config, so a rule switched off or reworded fails a test.
