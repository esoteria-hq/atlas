# The desktop installs and runs its scripts with Bun

Status: accepted (2026-11-21).

The desktop's packages are installed by Bun from `desktop/bun.lock`, and its `package.json`
scripts run through `bun run`. npm and `package-lock.json` are gone from the desktop. `bun fmt`
checks the format in Prettier's style, from `desktop/bunfig.toml` and `desktop/.gitignore`, and
Prettier is gone. `bun lint` runs every rule ESLint ran, from `desktop/.oxlintrc.json`, and
ESLint is gone with its plugins: react-you-might-not-need-an-effect's rules are copied into
`desktop/lint/`, as its package declared ESLint a peer Bun would install. `bun check` checks the
types, as TypeScript 7 does, in place of tsc. `bun test` runs the tests, still written to Vitest's
API, and Vitest is gone. Node 24 still runs the app's build and the engine's Canvas compiler.

Why: every CI job that needs the desktop's packages (eight engine test shards, two desktop test
shards, the desktop's static checks and the real app) ran `npm ci`. It took about 3 s when
setup-node's npm cache hit, and 26–56 s in every job of a run where it missed, as when a PR
changed the lockfile (p50 3 s, p95 36 s over 319 installs). Bun installs the same tree in under a
second, CI keeps `node_modules` itself between runs keyed on `bun.lock`, and the whole step takes
4 s with nothing kept and 1–2 s from the cache. Bun's lint, format and type checks, which the
next steps move to, are the larger gain.

- **The same versions.** `bun.lock` was migrated from `package-lock.json`: the same 731 packages
  at the same versions, and every dependency each package declares resolves to the same version
  in both trees. Four packages are hoisted differently (`isexe`, `lru-cache`, `mimic-response`,
  `which`: which of two copies sits at the top), which only code that requires a package it
  doesn't declare could see.
- **No install scripts.** `trustedDependencies` is empty, so Bun runs no package's install script.
  The four npm ran were not needed: esbuild's checks and swaps its binary for a faster start
  (its package finds the binary without it), electron-winstaller's picks a 7-Zip for Squirrel
  (the Windows build is NSIS), fsevents ships its binary, and Electron's binary comes from
  `electron/install.js`, run where it's needed, as before.
- **One Bun, a canary.** `1.4.5-canary.20261121.1` on npm (Bun 1.4.6-canary.1), pinned in
  `scripts/install-bun.mjs` with each platform's integrity. `bun lint`, which the desktop's lint
  moves to next, exists only there; one binary installs, runs the scripts and lints. Move to the
  first stable release that has it.
- **Fetched from npm, not with `oven-sh/setup-bun`.** setup-bun downloads from Bun's GitHub
  releases, where every canary is one `canary` tag that moves with each build, so it can't hold a
  canary still. npm keeps each canary under its own version and checksum.
  `.github/actions/desktop-packages` runs the script, then installs from the frozen lockfile.
- **electron-builder packages with Bun's layout.** It finds `bun.lock` (and `packageManager`) and
  collects the production packages by walking `node_modules`, since Bun has no command that lists
  the tree. Bun's hoisted layout (a single package, `configVersion` 0) is the flat one it expects.
- **`bun fmt` formats as Prettier did.** It flags the same 1,841 desktop files Prettier checked,
  and formats a deliberately misformatted copy of the tree byte for byte as Prettier does. One
  difference: inside a Markdown code block it doesn't reformat (an unknown language, or code
  that doesn't parse), Prettier strips each line's trailing spaces and `bun fmt` keeps them as
  written, so `desktop/scripts/check-markdown.mjs`, in the same lint step, fails trailing
  whitespace anywhere in the desktop's Markdown. Both take about 0.1 s where Prettier took 9–13 s.
- **`bun lint` holds what ESLint held.** `desktop/lint/config.mjs` writes `.oxlintrc.json`. A
  built-in rule takes one list of options per file, a later override's replacing an earlier's, so
  an override of a restricted-imports, -globals or -properties rule restates every list that
  covers its files. The selector lists ESLint ran under names of their own (`locales`, `memos`,
  `set-aside`, `effect-reads`, `edges`) run as one small plugin loaded under each name, so a
  suppression still names the one list it means. Each of the 1,807 linted files gets the same
  findings from both linters on one probe full of their mistakes, and the old rule tests pass
  against `bun lint` unchanged but for the rule names. Every other built-in rule that finds
  nothing goes on; `lint/left-off.mjs` names each one left off and why.
- **`bun check` reports what tsc did.** tsc ran each project with `--composite false`, which hid
  that the projects didn't list every file they import (39 TS6307) and two declaration errors in
  the tests' fake socket. The projects now list those files, and `bun check -b` checks all three
  in under a second. On planted errors in each project and in `src/shared`, both report the same
  20, file, line, column and code. The `typescript` package stays: the Canvas compiler runs it.
- **`bun test` gives each test the outcome Vitest gave it.** `desktop/scripts/test.mjs` runs the
  three kinds of file as `vitest.config.ts` split them (no DOM; jsdom with React's compiler; the
  render counts), each file's modules fresh, in shuffled order with its seed printed, and
  `tests/bun-setup.ts` gives every file what that config did (UTC's clock, Electron's path and
  named exports, the copy's shape). Side by side on one CI runner, all 13,106 tests had the same
  outcome under both. The shuffling found four tests leaning on another's leftovers, each fixed
  where it was left. Bun's `bun-types/vitest` gives the `vitest` imports their types.
- **Tests run on JavaScriptCore, the main process on Node.** `bun test` runs main-process code on
  Bun's runtime, which Electron's main process doesn't use, so a test of it can pass on behaviour
  only Bun has, or fail on behaviour only Node has: the meeting outbox relied on Node's `readdir`
  listing a folder sorted (it now sorts), and the `window.atlas` recording pinned V8's error words
  (it now records the error's class and that its message is its own). The four Node-reaching
  suites (process groups and pipes in the coding jobs, the Mac commands' box, the outbox's files,
  sockets to the engine) pass under both runners; the release still runs the app itself.
- **A release keeps nothing.** It signs what it builds, so it installs every package fresh rather
  than from a cache.

Considered:

- **pnpm.** Fast and strict, but a second tool to adopt for lint and format later; Bun is the
  plan's runner for those (`bun fmt`, `bun lint`, `bun check`).
- **Stable Bun 1.4.5 now, the canary later.** Two pins to move, and a second switch when lint
  moves.
