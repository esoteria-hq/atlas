---
name: swarm
description: Fan out several agents at once, collect their results and return one report. Use for "swarm this", verifying one change on several cases in parallel, races between approaches, and splitting an exploration.
disable-model-invocation: true
---

# Swarm

Open a todo list with the four phases before starting anything: Frame, Fan out, Collect, Report.

## 1. Frame

1. State what counts as done and what the swarm returns.
2. Choose the shape:
   - **Slices**: each worker gets a different part (a case, a file set, a question). Every slice
     needs a result.
   - **Race**: several workers get the same brief. Say up front how the winner is picked: first
     pass, rank all, or best of.
3. Give each worker its own place to write: its own worktree (`isolation: "worktree"` on the
   Agent call) when it changes files or builds the app.
4. When workers verify or measure a commit, every brief names the exact commit, and a
   measurement brief names the method (how many samples, what one sample is). The worker records
   both in its result.

## 2. Fan out

Start every worker in one message, in the background. Each brief stands alone: the goal, its
slice or race arm, how to verify, and what to report. Results are `PASS`, `ISSUES` or `BLOCKED`
with evidence; a worker that can prove a defect reports `ISSUES` and lists every one it can
prove, not only the first.

**Verifying Atlas with `verify-atlas`.** Each verifier reads `.claude/skills/verify-atlas/SKILL.md`, follows it, and works in its own worktree at the PR's head
commit (`git switch --detach <commit>` after `git fetch origin <branch>`), so builds don't
collide: runs share `desktop/out` only within one worktree. Each brings up its own run, drives its
slice of cases on the user's path, saves screenshots and `rpc` reads, and runs `down`.

- **By default the run goes in the worktree's own Linux container:** every driver command through
  `infra/verify-linux/verify` in place of `$V`. It stays off the user's screen, and this Mac holds
  about four at once.
- **A case that needs the Mac runs on the Mac:** the live model's judgment, or a Mac-only feature
  the container README lists. This Mac holds about three of those.
- Past either limit, start the next verifier as one finishes.
- A verifier is never the agent that wrote the code.

If a worker drops out, carry on with the rest and note it.

## 3. Collect

Read each result. Drop a result that doesn't name the commit and method its brief asked for, and
start that worker once more; a second miss is a gap, and a gap is not a pass. For slices, every
slice needs a result. For a race, apply the rule chosen in Frame. Check a claimed `PASS` against
its evidence (open the screenshot, read the `rpc` output) before counting it.

## 4. Report

One report in the chat: a table of slice or arm, result and evidence path; one line per issue;
gaps and dropouts; the race rule when there was one. No raw worker dumps.
