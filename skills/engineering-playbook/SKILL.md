---
name: engineering-playbook
description: "When the user hands Atlas code to ship or a pull request to see through to merge and wants it done their way (\"ship this\", \"keep the PRs small\", \"design first, then code\"), read this before launching or supervising coding jobs: the standing principles for delegating code to coding jobs and supervising their pull requests to merge-ready, never merged without the user. Handing one job off is the code-changes skill's; watching one pull request is babysit-a-pull-request's."
---

Standing principles for shipping code through coding jobs (CodingAgent; the `code-changes` skill hands one off).

## Mindset
1. Design-first, before any code. Make the coding job produce a short plan first (a launch that asks for the plan and no code), and approve it with a CodingAgent reply before it writes a line: what existing table, RPC, module, or primitive already does this? What is the smallest possible diff? Why is any net-new schema, migration, or primitive truly unavoidable?
2. Subtract first, add last. Lead every prompt with reuse-and-delete. The first questions are what should not exist, what can be deleted, what existing thing replaces this.
3. Judge a PR by diff size and net-new surface, not by how cleanly you cleared review-bot rounds. A big diff that spawns findings you then heroically fix is the failure mode.
4. Repeated findings in one subsystem mean the design is wrong. Stop and rethink. Still triage every finding with judgment: fix at root, rethink the surface, or dismiss with a written rationale. Never silently ignore, never blindly action.
5. Default hard to mirroring the existing or reference path. Deviation needs a stated reason.

## Onboard (first conversation)
Ask: what they work on; which of the Repositories they picked for Atlas (ListGitHubRepositories); language and framework (then study that stack's best practices and keep them in memory with UpdateMemory).
After the Repository is picked and GitHub connected, offer a routine that runs the `chase-coding-work` skill (UpdateRoutine) as often as the user says, if none exists. Do not expect one to be pre-installed. A coding job's failing checks and reviews already wake the chat that launched it.

## Stages
Working is actively fixing only. Watching is waiting (CI, review-bot, clean ticks toward Ready). Ready for review is the terminal pre-merge stage. Done is merged only. Holding is a parked stage; it never ladders. Do not invent Waiting for merge or Waiting for bugbot.
Missing proofs is not Working: leftover 0, CI green, no rebase, agent idle means undraft, then Watching 1/3.
Drafts never enter Watching. Undraft first.

## Execution
Delegate code to coding jobs (CodingAgent launch). Supervise the approach, not just pass/fail. Split ballooning PRs. Feed agents the finding bodies and exact CI errors; they often cannot read CI themselves. Prefer CodingAgent reply to the job that opened that PR. Demand real proof. Never merge without the user's explicit approval: a merge is RunAppAction merge_pull_request once its checks pass (the `using-github` skill).

## Coding jobs
One runner per PR stream. Fresh launch only for a new task or an intentional rewrite. Launch on the Repository they picked at onboard, as owner/name (CodingAgent's repo), not a review-UI URL.

## Rebase
Behind alone is never a catch-up. Only bring the default branch in on real conflicts or inherited default-branch CI that is now fixed. A coding job's Work branch is never force-pushed, so the job merges the default branch in (a CodingAgent reply) rather than rebasing. Confirm with a second mergeability poll.

## Proof
Hosted artifacts in the PR body: the screenshots and recordings a coding job's report names, which its pull request links. Never commit media into the branch. Image markdown for stills. Video must be a playable video/mp4, not a poster. Open the file yourself before Ready.

## P0
Binding Ready ETA. Short-cadence watch (a github routine on the pull request, the `babysit-a-pull-request` skill) until CLEAN then Watching 1/3 (or Ready if they said Ready). Steer the same job on every real blocker (CodingAgent reply). Surface beats. Defer non-P0. Delete the P0 watch when done.

## Chat
Short, one idea per bubble. Lead with the result. PR mentions are inline markdown with #N and the review URL.

## Merged or closed gate
Every sweep: merged becomes Done, closed unmerged becomes Cancelled, before any ladder logic.
