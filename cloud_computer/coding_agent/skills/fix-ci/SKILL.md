---
name: fix-ci
description: "Load when the job says a pull request's or branch's CI checks are failing, or gives you a failing check's log, and asks you to make them pass: find the first actionable error, reproduce it here, make the smallest safe fix, and repeat until green. It sends you to systematic-debugging for a failure whose cause isn't plain."
---

# Fix CI

## When to use

A branch or pull request has failing checks and needs a fast, step-by-step path to green.

## Where the failures come from

- **The job's prompt.** Atlas reads the checks on GitHub and usually gives you the failing checks'
  names, their commands and their logs. Start there.
- **`gh`, when it works here.** Run `gh auth status`; if it is signed in, read the checks
  (read only; don't re-run, merge or edit anything on GitHub):

  ```bash
  gh pr view --json number,url,headRefName
  gh pr checks --json name,bucket,state,workflow,link   # every check attached to the PR
  gh run view <run-id> --log-failed                     # a GitHub Actions run's failing logs
  ```

  `gh pr checks` is the truth for the pull request; `gh run list` only covers GitHub Actions.
- **Neither:** say in your final words that you need the failing checks and their logs, and stop.

## The workflow

1. **Find the first actionable error** of the failing checks: the first real error in the log,
   not the cascade after it. A check that links elsewhere (a hosted service): find the failing
   command or service from what the link and the log say.
2. **Reproduce it here.** Read the workflow under `.github/workflows/` to learn the exact command,
   its versions and its environment (read it only; never change it), and run that command in the
   repository. A failure you can reproduce is one you can prove fixed. If its cause isn't plain,
   load `systematic-debugging`.
3. **Make the smallest safe fix** for that one failure.
4. **Run the command again** until it passes, then the checks near it (the same job's other
   steps, the linters) so the fix doesn't break the next one.
5. **Commit** the fix on the job's Work branch. Push it if your brief says to; Atlas then watches
   the checks and tells you in a follow-up if one still fails, and you start again at step 1.

## Guardrails

- One actionable failure at a time; small, low-risk changes before broad refactors.
- Never change `.github/workflows/` or other CI configuration to make a check pass, and never
  skip, delete or loosen a test to get green. If CI itself is wrong, say so in your final words.
- Never use `--no-verify` or bypass hooks; fix what they report.
- A failure clearly unrelated to this change that the base branch has already fixed: bring the
  base branch in (`git fetch origin <base>` then `git merge origin/<base>`, loading
  `fix-merge-conflicts` if it conflicts) instead of piling unrelated fixes into this change.
- A failure that looks flaky: run it several times here; if it passes some and fails others,
  report the evidence (how many runs, which failed) rather than "fixing" it blindly.
- Never rewrite pushed history or force-push; never commit to another branch.

## Final words

- The failing check and its root error
- The fixes, in the order you made them, and the command that now passes
- What still fails or wasn't reproducible here, and the next step
