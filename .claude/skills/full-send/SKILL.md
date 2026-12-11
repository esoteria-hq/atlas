---
name: full-send
description: Take a bug or feature through poteto-mode, verify-atlas, a ready PR, green CI, and merge it into main. Use when the developer says "full send".
disable-model-invocation: true
---

# Full send

Take the requested change from its current state to a merged PR on `main`.

## Workflow

1. **Run full stop.** Read `.claude/skills/full-stop/SKILL.md` and follow steps 1 through 4 (sync and branch, `implement` with `poteto-mode` and `verify-atlas`, open a ready PR that passes `scripts/check_pr_evidence.py`, and watch CI to green with `.claude/skills/full-send/scripts/pr-wait <pr> --until green`).
2. **Check freshness before merging.** Fetch `origin/main` and check `gh pr view <pr> --json state,isDraft,headRefOid,mergeStateStatus`. If the PR is `BEHIND` or `DIRTY`, or if new commits on `origin/main` touched files this PR modifies or calls, rebase onto `origin/main`, push with `git push --force-with-lease`, and wait for `pr-wait <pr> --until green` to exit 0 again.
3. **Merge and confirm.** Run `gh pr merge <pr> --merge` (this repo merges with a merge commit through the merge queue; never use `--admin`). Wait until `gh pr view <pr> --json state,mergeCommit` reads `MERGED`. If the merge queue ejects the PR, rebase onto `origin/main`, fix the failure at its cause, push, wait for green, and merge again (at most three rounds before stopping to ask).
4. **Report.** Give the goal, the PR link and merge commit, what changed for the user, the `verify-atlas` run id and cases driven, and what is done and left to do.

## Boundaries

The same boundaries as `.claude/skills/full-stop/SKILL.md` apply, except merging this task's PR once green is granted. Never deploy, release, touch production, act on real user accounts in a kept profile, delete data, push directly to `main`, close other PRs, or bypass branch protection (`--admin`).
