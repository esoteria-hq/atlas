---
name: fix-merge-conflicts
description: "Load when a merge in the job's repository stops on conflicts, or the job asks you to bring the base branch into the Work branch or to fix a pull request that no longer merges cleanly: resolve every conflict without interactive tools, check the build and tests, and commit the merge."
---

# Fix merge conflicts

## When to use

The Work branch has merge conflicts (a merge stopped on them, or the pull request says it can't
merge) and needs a reliable path back to a state that builds.

## Bringing the base branch in

Merge, don't rebase: a rebase rewrites commits that may already be pushed, and the Work branch
takes no force-push.

```bash
git fetch origin <base>
git merge origin/<base>
```

`<base>` is the branch the job's pull request targets (the default branch unless the job says
otherwise).

## The workflow

1. **Find every conflicted file:** `git status` (both modified) and `git diff --name-only
   --diff-filter=U`, then search the repository for leftover markers:
   `grep -rnE '^(<<<<<<<|=======|>>>>>>>)( |$)' -- .` (skip vendored and generated folders).
2. **Understand each side** before choosing: what each branch meant to do (`git log --merge -p
   -- <file>`, `git show :2:<file>` for ours, `git show :3:<file>` for theirs).
3. **Resolve each conflict** with small, correctness-first edits, editing the file (never an
   interactive merge tool). Keep both sides when that is safe; otherwise choose the version that
   builds and keeps public behaviour stable, and carry this branch's intent onto the base's new
   code.
4. **Regenerate lockfiles** with the package manager (`npm install`, `uv lock`, `poetry lock`,
   `cargo update -p <name>` and the like), never by hand-editing them.
5. **Check it:** build or compile, lint, and run the tests that cover the files that conflicted
   and what changed around them.
6. **Commit the merge** on the Work branch once no file holds a marker: `git add <files>` by name,
   then `git commit --no-edit` (the merge's own message), or say in the message what was resolved
   and how.

## Guardrails

- Keep changes small and readable; no broad refactors while resolving.
- No conflict marker left in any file.
- Never resolve a conflict under `.github/workflows/` by changing it beyond the base's version;
  take the base branch's version there and say so in your final words.
- Don't push, tag or force anything during resolution; push afterwards only if your brief says to.
- A conflict you can't resolve without a decision about behaviour: run `git merge --abort`, and
  end your turn naming the files and the choice that has to be made.

## Final words

- The files resolved
- The notable choices, and why
- The build and test results
