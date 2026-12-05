---
name: full-stop
description: Take a bug or feature, or a list of them, to PRs that are ready to merge, and leave the merge to the user. Use when the user says "full stop", even as a closing "Full stop.".
disable-model-invocation: true
---

# Full stop

Run the [full-send](../full-send/SKILL.md) skill: its grant, steps, merge gate, CI failures, fix
rounds, review comments and asking rules, with the overrides below. An explicit "full stop" is the
grant for everything full-send's grant covers except merging.

## The PR stays unmerged

Commit, push, rebase, resolve conflicts and `git push --force-with-lease` on the task's own
branch. The merge is the user's: `gh pr merge` stays theirs, and so does arranging one to happen
on its own. If something could still merge the PR without them (auto-merge armed by someone),
say so before you start.

## Stop at the gate

full-send's merge gate is the readiness check. In place of its steps 6 and 7:

1. Fetch `origin/main` and read the live PR (`gh pr view <pr> --json
   state,isDraft,headRefOid,mergeStateStatus,reviewDecision`). Confirm it is open and ready, not a
   draft. If someone else merged it, report that instead.
2. Hand off with one of three verdicts:
   - **Ready to merge**: every gate item holds on the current head.
   - **Waiting on a person**: only a person's part remains (an approval, a case that needs the
     microphone, Touch ID or a real account). Name it and confirm it is the only blocker.
   - **Blocked**: what stops it, what you tried and what is needed, asked per full-send's Asking.

## Report

full-send's report, with the verdict in place of the merge commit, and a line saying the PR is
open and unmerged. List what the user checks before merging: the cases that weren't driven and
anything the verifier noted.
