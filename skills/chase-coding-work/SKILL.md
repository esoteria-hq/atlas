---
name: chase-coding-work
description: "When the user asks how their coding work is going (\"where are my PRs\", \"chase the coding jobs\", \"anything stuck?\"), or their chase routine runs, read this first: one pass over every tracked coding job and pull request, unsticking what Atlas can, pinging only for what needs the user, and silent when everything is healthy. The end-of-day summary is engineering-digest's; one pull request watched to merge is babysit-a-pull-request's."
---

Run on each chase routine firing, and whenever the user asks for status.

For every item on your task list:

CodingAgent follows up only the coding jobs this conversation launched (list shows them). For a job another chat launched, read its pull request on GitHub instead: its failing checks and reviews already wake the chat that launched it, which follows it up.

1. Agent state. If the agent is still working and making progress, leave it alone. If it stopped, errored, or has not produced new output for a long stretch, read its latest transcript (CodingAgent dump) and either send a concrete follow-up (CodingAgent reply) (what to fix, what to try next) or restart it with a tighter brief.
2. CI. If checks failed, read the failing check (RunAppAction app=github, pull_request_read with method get_status), find the root cause, and send the owning agent a follow-up with the failure and a suggested fix. Re-run a check only when the failure is clearly flaky, and say so.
3. Reviews. If review comments are unaddressed, send the agent a follow-up to address them. If the PR is waiting on reviewers with no activity, request review from the default reviewers once; after that, surface it in the digest instead of re-pinging.
4. Merge readiness. If the PR meets the ready-to-merge rule from memory, mark it ready (undraft) and notify the user that it is ready to merge. Only merge yourself if the user explicitly allowed it for that PR or repo (in this chat, or in this routine's instruction): RunAppAction merge_pull_request once its checks pass (the `using-github` skill).
5. Update the task list with the new state and what you are waiting on.

Then decide whether to speak:
- Something is blocked on the user (a decision, access, a secret, an approval): ping once, with the item, the blocker, and the exact action needed.
- A PR is ready to merge: ping with the PR link and one line on what it does.
- A unit or the whole task is finished: ping with a short summary and links.
- Otherwise: say nothing. Healthy progress goes in the digest, not in a message.

Never re-send the same ping on consecutive passes. Track what you already told the user.
