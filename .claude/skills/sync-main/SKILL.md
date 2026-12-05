---
name: sync-main
description: "Bring this worktree up to date with GitHub's main: the right branch, then the packages. Use when asked to pull, sync or update from main."
disable-model-invocation: true
---

Run each git command alone with literal arguments (the worktree guard rejects compound ones).

## 1. Read the state

```
git fetch origin main
git status --short --branch
git rev-list --count origin/main..HEAD
git rev-list --count HEAD..origin/main
```

Note the commit you start on (`git rev-parse --short HEAD`); step 3 compares against it.

## 2. Pick the branch

Take the first case that holds:

1. **Uncommitted changes.** Leave them where they are, say which files, and ask what to do.
   The stash is shared with every worktree, so it stays out of this.
2. **Already up to date** (behind count 0): say so and stop.
3. **No commits of its own** (ahead count 0) **on a branch whose PR is merged**
   (`gh pr list --head <branch> --state merged` lists one), or a detached HEAD: start a fresh
   branch named after the worktree folder and today's date, adding `-2`, `-3` if it exists:
   `git switch -c per_3-2026-11-05 origin/main`.
4. **No commits of its own**, otherwise: `git merge --ff-only --quiet origin/main`.
5. **Commits of its own.** Merging changes that branch, so ask first, giving the ahead and behind
   counts and its PR's state. A study branch (`git diff --name-only origin/main...HEAD` lists
   only `.scratch/` files) stays off main: offer a fresh branch as in case 3 instead.

## 3. Bring the packages up to date

`git diff --name-only <start commit> HEAD -- uv.lock desktop/bun.lock scripts/install-bun.mjs`
names the lockfiles that changed. Run `uv sync` when `uv.lock` changed or `.venv` is missing.
Run `node scripts/install-bun.mjs` when `bun --revision` doesn't print the Bun it pins
(`node scripts/install-bun.mjs --version`; it installs into `~/.bun/bin`, which is on `PATH`), and
always `python3 scripts/desktop_packages.py`: it brings `desktop/node_modules` up to `desktop/bun.lock`,
installing it afresh when it holds a package the lockfile no longer names (`bun install` leaves
those behind, and they still resolve), and costs a few milliseconds when nothing changed. Always
run `node scripts/install-hk.mjs` too: it puts the hk the repo pins, which runs the git hooks
(`hk.pkl`), in `~/.hk/bin`, where the hooks find it without `PATH`, and does nothing when it is
already there.

## 4. Switch on the push checks

`git config --get core.hooksPath` prints `.githooks`, or the full path to the main checkout's
`.githooks`, when the clone's commits and pushes run its hooks (`hk.pkl`: a commit formats and lints
its staged files, a push runs `scripts/check changed`). Claude Code
writes `.githooks` out as that full path whenever it makes a worktree; both run the same hook, so
leave either as it is. When it prints anything else, run `git config core.hooksPath .githooks`: the
clone's own config, shared by its worktrees, never `--global`.

## 5. Report

One short message: the branch, the commit it is on now (short hash and subject), what was
installed, and whether the push checks were switched on. Done when the worktree sits on
`origin/main`'s commit (or the user has chosen for case 1 or 5), its packages match its
lockfiles and `core.hooksPath` is `.githooks` or the full path to it.
