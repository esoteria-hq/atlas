# The renderer keeps its speed and its look by checks

Status: accepted (2026-11-10).

The main window could get slower or drift in look with nothing failing: React's compiler silently
left out 78 functions in 64 files, seven animations ran forever, the window's redraws weren't
counted, and screens restyled shared buttons where they used them. T3 Code holds each of these with
a check rather than a habit, and so does Atlas now, each failing with the fix named:

- **Every renderer file compiles under React's compiler** (`desktop/tests/react-compiler.test.ts`),
  and hand-written `useMemo` and `useCallback` fail lint (`memos`): the compiler keeps values the
  same between renders, so a memo is noise, and a function a memoized child needs kept comes from a
  module-level factory. A promise in a handler is `await attempt(promise)` (`lib/attempt.ts`), since
  the compiler can't compile `try … finally`.
- **No animation plays forever** but while Atlas is doing something that moment
  (`desktop/tests/motion.test.ts`, its list kept as data with why): what waits on the user breathes
  a few times and holds still.
- **The main window's redraws have budgets** (`desktop/tests/renders`): moving between pages,
  typing and a streaming reply are counted on a fake clock and fail past `render-budgets.json`.
- **A shared control owns its look** (`ui-looks/layout-only`): a call site's `className` on Button,
  Chip, Keycap or Textarea says only where it sits (`LAYOUT_UTILITIES`); a shared look becomes a
  variant or size, a one-feature look that feature's own component.

## Considered options

- **Comparing redraws with `main` in CI**, as T3 Code's script does. It needs two checkouts per run;
  a budget committed beside the scenarios shows a change's redraws in its own diff instead.
- **Opting files out of the compiler** (`"use no memo"`) where it refused them. Each opt-out is a
  component that redraws more; only `lib/use-now.ts`, whose clock read must not be cached, is out.

## Consequences

- A budget that moves is rewritten with `ATLAS_RENDER_BUDGETS=write` in the change that moved it.
- A new never-ending animation, or a control restyled in place, fails until it's added to its list
  with why or given a variant.
- A raw button, link, button input, textarea or `role="button"` element drawn as a control is
  refused (`ui-looks/raw-control`) unless it states
  its kind (`data-raw`) or role; selects and text inputs aren't checked until an Input or Select
  control exists. A wrapper that passes its own `className` through to a Button isn't followed.
