---
name: correct
description: "Find the mistakes agents keep repeating in this repo and make each one impossible. Try architecture first, then types, then a lint whose error names the fix, then a test, and write docs last. Prove each check fails on a real past mistake. Repeat this each time the developer corrects you. Use for /correct, or when the developer corrects a mistake an agent has made before."
disable-model-invocation: true
---

# Correct

The developer keeps correcting agents in this repo for the same mistakes. Change the repo so the next agent can't make them.

Assume every contributor is an agent that sees only the files it opened, copies the nearest example, and takes the shortest path that compiles. Design the repo so a change that looks right from one file is right for the whole repo.

## Find the mistake classes

First, read recent commits, reverts, review comments, the agent instruction files (`AGENTS.md` and each area's `AGENTS.md`), and comments that explain workarounds. When this session has a memory directory, read the developer's saved corrections in it (its feedback memories) too. Group the mistakes into classes. A class counts once it has happened twice.

## Fix each class at the highest level that works

1. **Eliminate it with architecture.** Give each piece of state one owner and each task one supported way. Hide internals so the wrong import fails (`[tool.importlinter]` in `pyproject.toml`, the desktop's lint rules in `desktop/lint/` and `tsconfig.web.json`). Replace hand-synced lists with one source of truth. Delete old ways and dead code an agent would copy.
2. **Enforce it with types so the bad state can't be written.** If bad code still compiles, add a lint or a check in `scripts/check` whose error names the file, type, or function to use instead. If the pattern is already common, fail only when a change adds more.
3. **Test the behavior.** Fix or delete any test that still passes when the behavior it checks breaks, or that fails when only the internals change.
4. **Write docs or agent rules last, only for judgment calls.** Nothing fails when an agent skips them.

Moving an enforced boundary means changing its rule and adding an ADR in the same commit (`CODING_STANDARDS.md`, Definition of done, item 6).

## Fix and prove

Then fix the most frequent classes now, one commit each. Prove each new check fails on a real past mistake. Run the same command locally and in CI: a new check goes into `scripts/check`, which is what CI runs. Exceptions go on the offending line with a reason, an expiry date, and the developer's approval.

## Keep the guide honest

Last, the area's guide keeps only rules no check holds; a rule whose check's message names the fix leaves the guide (`CODING_STANDARDS.md`, Definition of done, item 4). When the developer corrects you, fix the mistake. If the guide already said the rule and nothing enforces it, that's a repeat, so fix it at the highest level in the same change.

**Reply:** each class with its evidence, the level you picked, and why a higher level didn't work.
