---
name: full-stop
description: Take a bug or feature through poteto-mode, verify-atlas, a ready PR, and green CI, then stop without merging. Use when the developer says "full stop".
disable-model-invocation: true
---

# Full stop

Take the requested change from its current state to an open, ready PR with green CI, and leave the merge to the developer.

## Scope and boundaries

An explicit "full stop" grants permission for this task to rebase the task branch, push with `git push --force-with-lease`, and run the local checks and `verify-atlas` runs needed to prove the change.

It never covers merging the PR, enabling auto-merge, deploying or releasing, touching production, acting on real user accounts in a kept profile, deleting data, pushing to `main` or another branch, closing other PRs, or bypassing branch protection (`--admin`). Stop and ask the developer if anything hits those boundaries.

## Workflow

Run each git command alone with literal arguments in a worktree. Keep going from step 1 to step 5 without stopping while CI runs.

1. **Sync and branch.** Read `.claude/skills/sync-main/SKILL.md` and bring the worktree up to date if behind `origin/main`. Work on a feature branch named for the change, never `main`.
2. **Build and prove.** Read `.claude/skills/implement/SKILL.md` and follow it in full (`poteto-mode` playbook, local `scripts/check changed`, real-app `verify-atlas` proof, and `verify-atlas publish` before and after screenshots for any screen change). Commit the verified work on the task branch.
3. **Open a ready PR.** Rebase onto current `origin/main` and push. Let the pre-push hook (`scripts/check changed`) run and fix anything it rejects. Write the PR description using the template below into a scratch file, validate it with `uv run python scripts/check_pr_evidence.py --body-file <file>`, and open a ready PR with `gh pr create --base main --body-file <file>` (never `--draft`, because CI skips drafts).
4. **Watch CI to green.** Run `.claude/skills/full-send/scripts/pr-wait <pr> --until green` and wait for it to finish. Exit 0 means every check on the head commit passed. Exit 1 means action is needed: read failed job logs (`gh run view <run> --log-failed`), handle them per **CI failures** below, and start `pr-wait` again after any push or rerun.
5. **Confirm and stop.** Fetch `origin/main` and inspect the PR (`gh pr view <pr> --json state,isDraft,headRefOid,mergeStateStatus`). Confirm it is open, ready (not a draft), green on the latest head, and unmerged. Report the result per **Reply**.

## CI failures

- **Listed in `docs/flaky-tests.md`.** Rerun failed jobs once (`gh run rerun <run> --failed`). Failing twice counts as real.
- **Unlisted test failure.** Run it alone locally. If it passes alone, add it to `docs/flaky-tests.md` in a fix round. If it fails alone, treat it as real.
- **Behind `origin/main`.** If `git merge-base --is-ancestor origin/main HEAD` fails and the failure is outside this PR's changes, rebase onto `origin/main` and push.
- **Real failure.** Fix it test-first, re-run `verify-atlas` if behaviour changed, push, and restart `pr-wait --until green`.

If the same failure survives three fix rounds, or you cannot reproduce or prove the change, stop and ask the developer with the PR link and exact blocker.

## PR description

Title says what changes for the user in plain words. Omit any section that has nothing to say.

```markdown
## What was wrong
The problem as the user met it, one to three sentences.

## The fix
What changed and why, in a few bullets.

## Tests
The tests added or updated and what ran locally.

## Driven in the real app (verify-atlas)
Run `<run id>`, `<up flags>`, live model or "scripted: real engine and UI, no live-model judgment".
Each case: what was driven, what showed, and its evidence (screenshot, `rpc` read).
Not driven: each case with what it waits on.
<or> Nothing to drive: <reason>

## Before and after
<When a screen changed, paste the lines `verify-atlas publish` printed.>
| Before (main, run `<run id>`) | After (run `<run id>`) |
|---|---|
| ![Before](…) | ![After](…) |
<or> Nothing to show: <reason>
```

## Reply

State the goal, the PR link (explicitly noting it is open and unmerged), what changed for the user, the `verify-atlas` run id and cases driven, CI status, and what is done and left to do.
