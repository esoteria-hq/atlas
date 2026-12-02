---
name: simplify-code
description: "Load when the job asks you to simplify, clean up, tidy or deslop code (its own changes, a branch, a commit or named files): four focused reviewers for reuse, quality, efficiency and depth of fix, then the fixes worth making, keeping behaviour the same. Not a bug hunt; for that use code-review."
---

# Simplify code

Review the changes with four focused reviewers running side by side, merge what they find, and
apply the fixes worth applying.

**This is a cleanup pass, not a bug hunt.** You are improving code that already works: removing
duplication, flattening needless complexity, cutting waste, deepening band-aid fixes. Correctness
review is `code-review`.

**Core principle:** four narrow reviewers beat one broad one. Each searches the repository deeply
for one kind of problem without spreading its attention over all four.

## When to use

When the job's prompt says "simplify", "clean up", "tidy", "deslop" or "remove the slop" for some
code. Honour what it adds:

- **A focus** ("focus on efficiency"): run only that reviewer, or weight the result toward it.
  Focuses: reuse, quality (or simplification), efficiency, altitude.
- **Report only** ("don't change anything"): run the reviewers, report, apply nothing.
- **A scope** ("the last commit", "this branch", "src/foo.py"): narrow the diff (Phase 1).

Don't run it after every edit or tack it onto unrelated work; it costs four subagents.

## Phase 1: the changes

```bash
git diff                  # not yet committed
git diff HEAD             # with staged changes
git diff HEAD~1           # "the last commit"
git diff <base>...HEAD    # "this branch", "the job's work"; <base> is the branch it started from
git diff -- src/foo.py    # named files
```

No diff and no named files: say there is nothing to simplify and stop. A very large diff (over
about 2,000 changed lines): scope it down (by folder or commit) before going on.

## Phase 2: four reviewers side by side

Start all four in one go with the `task` tool. If you can't start subagents, work through all
four angles yourself, one after another, to the same standard, and say in your final words that
it was a single pass.

Give **each** reviewer the **whole** diff (cross-file problems hide in the gaps) and the
repository's path. Tell each to:

- Search the repository for evidence; don't reason from the diff alone.
- **Apply Chesterton's fence:** before flagging anything for removal, `git blame` the line to learn
  why it exists. Can't tell? Mark it `confidence: low`.
- Report each finding as
  `file:line → problem → cost → suggested fix | confidence: high/medium/low | risk: SAFE/CAREFUL/RISKY`.
  The cost (what is duplicated, wasted or harder to maintain) makes each finding justify itself.
  **SAFE** is proven not to change behaviour (unused imports, commented-out code, pass-through
  wrappers); **CAREFUL** improves without changing meaning (rename a local, flatten a ternary,
  extract a helper); **RISKY** may change behaviour or a public contract.
- Skip nits and style-only churn.

The four goals (drop any the focus excludes):

**1. Reuse.** Find code that duplicates what the repository already has: new functions that copy
existing ones; hand-rolled logic an existing helper already does (string or path handling,
environment checks, type guards, parsing). Name the existing thing and where it lives.

**2. Quality.** Redundant state (values that copy or could be derived from other state, caches
that needn't exist); parameter sprawl; copy-paste with variations that should share one
abstraction; leaky abstractions; raw strings where a constant or enum exists; deeply nested
conditionals (flatten with early returns or a lookup table); and AI slop: comments restating the
code or out of step with the file's style, defensive checks and try/catch blocks unusual for a
trusted path, casts to `any` only to silence the type checker, anything inconsistent with the
file and the code around it. Give the concrete refactor.

**3. Efficiency.** Unneeded work (repeated computation, repeated file reads, duplicate calls, N+1
access); independent operations run one after another; heavy work on startup or per request;
checking before acting instead of acting and handling the error; memory that grows without bound,
missing cleanup, leaked handles or listeners, closures keeping a whole scope alive; reading whole
files when a slice would do; silent failures (empty catch blocks, ignored errors). Give the fix
and why it is faster or safer.

**4. Altitude.** Fixes at the wrong depth: a special case in a generic path for one caller, a
symptom patched at one call site while its siblings keep the flaw, a workaround on a workaround, a
wrapper avoiding the thing that needs changing, a flag routing around a broken default. Name the
mechanism being dodged and the deeper fix, and say honestly when that fix is its own piece of
work. Compatibility shims, staged migrations and isolation around vendored code are deliberate;
don't flag them.

## Phase 3: merge and apply

1. **Merge** the findings, collapsing two that target the same line or the same mechanism.
2. **Drop** weak or wrong ones; you have the most context.
3. **Resolve conflicts** in this order: correctness, then the job's focus, then readability and
   reuse, then micro-performance. Of two exclusive, defensible suggestions, pick the one that
   touches less code and note the other.
4. **Apply by risk:** SAFE first, then the tests. CAREFUL next, one file at a time, the tests
   after each, reverting any that breaks. RISKY last, and **not applied**: list each with its risk
   and test coverage in your final words, so Atlas can ask the user. Altitude findings usually land
   here. Report-only: apply nothing.
5. **Verify:** the tests for the files you touched, and the repository's linter or type checker.
   A fix breaks a test: revert that fix and report it.
6. **Commit** on the job's Work branch, and end with a short list of the fixes by reviewer and
   risk, plus what you skipped and why (and that it was a single pass, if it was).

## Pitfalls

- **Not more than four reviewers.** More means more cost and more conflicts, not more coverage.
- **The whole diff to each.** Splitting it hides cross-file duplication and N+1s.
- **Reviewers search, they don't guess.** A reuse finding with no `file:line` evidence is noise.
- **Applying isn't rewriting.** Keep edits to what the diff touched plus what a fix needs.
- **Don't drift into bug hunting.** A real bug found goes in your final words as its own note.
- **Follow the house style.** The repository's `AGENTS.md`, `CLAUDE.md` and linter config go into
  the reviewers' instructions.
- **Dead-code tools over-report.** `knip`, `ts-prune` and `depcheck` flag exports used
  dynamically; `grep` for the name before removing anything.
- **Public names are contracts.** Exports, routes, database columns and config keys are RISKY to
  rename.
- **Error handling that looks unneeded** may be deliberate; flag it, don't remove it.
