# A list of changes

When "full send" or "full stop" comes with more than one bug or feature, you coordinate and never
write the code. Each item gets its own agent (its **owner**), and nothing counts as done until
agents that didn't write it have proven it in the real app. You start the reviewers and
verifiers, never the owner: an owner wants its PR green, so a verdict it arranged isn't
independent.

"Full send" merges each item once its gate holds; "full stop" leaves each PR ready to merge. The
grant and its limits are the skill's. The user isn't watching: a question parks its item for the
final report, and the other items carry on.

## Start

1. Read the list back in one message, then begin: each item as you understand it, and anything
   that will need a person (a real account, the microphone, Touch ID, a deploy).
2. Bring the worktree up to date: read `.claude/skills/sync-main/SKILL.md` and follow it. Make the run's folder `.full-send/<run>/`
   (`<run>` is the start time, `YYYY-MM-DD-HHMM`; the folder is git-ignored) with `queue.md`, one
   row per item: item, status, owner, branch, PR, head commit, verdict, waiting on. Keep a decision
   log there with the show-me-your-work skill (read `.claude/skills/show-me-your-work/SKILL.md` and follow it) and log every decision below in it.
3. For a run you expect to take over an hour, run the `loop` skill with `1h` and the prompt "Audit
   the full-send list run in `.full-send/<run>/` per `.claude/skills/full-send/list.md`, Audit."

## Each item

1. **Owner builds.** Start the owner in the background with `isolation: "worktree"`. Its brief
   stands alone: the item in the user's words (a ticket's path when it is one), and this:

   > Read `.claude/skills/full-send/SKILL.md` and follow it as an owner: steps 1, 2, 4 and 5, so the PR is open, proven and
   > green. Skip step 3 and steps 6 and 7: the coordinator reviews, verifies and merges. You can't
   > reach the user; when the skill says to ask, stop and report `BLOCKED` with the question.
   > Report: the PR link, the head commit, `git merge-base origin/main HEAD`, the patch-id
   > (`git diff <merge-base> HEAD | git patch-id --stable`), each verify-atlas run id with its
   > cases, and anything not driven with what it waits on.

   Items run side by side, each from `main`. An item that needs another item's change waits until
   that one merges ("full send") or is reported as waiting on it ("full stop").
2. **You verify.** When an owner reports, start in one message:
   - a reviewer that reads `.claude/skills/review/SKILL.md` and follows it over the PR's diff;
   - a swarm of verifiers (read `.claude/skills/swarm/SKILL.md` and follow it) on the reported head commit, one slice per case the item names, plus
     one lane that drives the main case on `origin/main` first, so a bug is seen failing there and
     passing on the head. For a screen change that lane also checks the PR's `## Before and after`
     pictures show the screens the description claims, on main and on the head.

   Check each finding against the code yourself. The verdict is `PASS` only when every case
   passed with evidence you opened, and the review has nothing real left. Record it with the
   patch-id.
3. **Fix rounds.** Real findings go to a fresh owner (never the old one), briefed with the item,
   the branch, the findings and their evidence, to fix in one full-send fix round and watch to
   green. After a fix, one verifier on the new head is enough unless the fix changed the design.
   Three rounds at most; then park the item with what's left.
4. **Finish.**
   - "Full stop": the item is ready when the merge gate holds except the merge itself. Leave the
     PR open.
   - "Full send": merge per the merge gate and step 6, one PR at a time. A merge that moves `main` under another ready PR: if `main`'s new commits touch that
     PR's files or what it calls, a fresh agent rebases it and waits for green. An unchanged
     patch-id keeps its verdict; a changed one gets one verifier.

## Capacity

Atlas runs in Linux containers (`infra/verify-linux/verify`): this Mac holds about four at once,
plus about three on the Mac itself for live-model and Mac-only cases, counting owners' own proof
and verifiers. Each agent ends its container run with `infra/verify-linux/verify down`, which
removes the container; one left behind stops after 60 idle minutes. Start owners two at a time and
the next as one reports. Start nothing new while
`uptime`'s load is above three times the CPU count.

## Audit

Read this file and `queue.md`, then check the live state, not the agents' last words: `gh pr view
<pr>` for each PR, the branch's last commit, the log's last row. An agent is stuck when it has
pushed nothing and logged nothing for 45 minutes, or keeps failing the same way: stop it and start
a fresh one with the item, its branch and what was done so far. Fix any row of `queue.md` that no
longer matches, and log one row per audit.

On "stop" or "hold": stop every agent, start nothing new, record where each item stands, and
report.

## Report

When every item is merged, ready or parked, write `.full-send/<run>/report.md` and give it as your
final message, in the user's plain words:

1. One line on what got done.
2. Each item: its PR link, merged or ready or parked, the verdict and its evidence (run ids), and
   what it waits on.
3. What the user must decide, as numbered questions with your recommendation first.
4. Follow-ups found along the way.
5. The `Attention` section from `show-me-your-work`'s second-model read of the log.
