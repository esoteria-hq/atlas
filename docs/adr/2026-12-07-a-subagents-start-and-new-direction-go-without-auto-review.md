# A Subagent's start and new direction go without Auto Review

Status: accepted (2026-12-07).

Amends [2026-10-29-auto-review-checks-actions-under-a-code-floor.md](./2026-10-29-auto-review-checks-actions-under-a-code-floor.md):
the calls Auto Review checks as they run no longer include starting a Subagent (`Task`) or
steering one (`MessageSubagent`).

A user asked "what are the flights?". Atlas started a computerUse Subagent to read IndiGo's fares,
and the chat showed "Allow Atlas to start a Subagent?" with "Auto Review couldn't check this one.":
the reviewer's one try had failed, so the start waited on the user. The user asked why a lookup
needed their permission at all.

## Decision

- **A Subagent's start and new direction change nothing outside Atlas, so nothing checks them.**
  `Task` and `MessageSubagent` declare no effects, as `CheckSubagent` and `StopSubagent` already
  didn't. No reviewer is asked, no card is made, and a failed review can't stop the start.
- **What the Subagent does is still checked, one action at a time.** Each Subagent runs with its
  parent's reviewer (`harness.agent`), and every changing tool it is offered goes through the same
  action decision as in the chat: clicks, typing and pages on the cloud computer, its commands and
  deletes, app writes, a website send. Sends, coding jobs and further Subagents aren't offered to a
  Subagent at all (`subagent_types`). The reviewer never trusted the Task's prompt: a Subagent's
  reviews read the user's own chat (`auto_review_runs`, `auto_review_excerpt`). So checking the
  start added a second look at intent that the actions get anyway.
- **The reviewer prompt stays whole** (`atlas/harness/auto_review_prompt.txt`, edited only to swap
  a name, as `docs/guides/harness/auto-review.md` says). It already allowed a start by default,
  because "a subagent's later concrete actions remain inside Atlas's per-action Auto Review loop".
  Its lines on a Subagent's start no longer come up. The reviewer's answer form
  (`atlas/harness/auto_review_answer.py`), which names a Subagent's launch or steer prompt, stays
  as it is for the same reason.
- **Other agents work the same way.** Hermes gates a child's dangerous commands, not its
  `delegate_task`. Claude Code doesn't gate its Task tool.

## Consequences

- A start no longer waits while another card holds the turn. The Subagent's own changing calls
  still do (`auto_review_gate.locked`).
- Deny on an Auto Review card no longer refuses a later start in the same chat. There is no such
  card any more.
- `Task` and `MessageSubagent` lose the retry fields (`request_approval`, `block_reason`).
- The Trail no longer records "Started on “…”" or "Gave new direction on “…”": those receipts were
  kept only for a reviewed call. A start changes nothing, like the reads that leave no receipt.
  Receipts already kept still show.
- Cards and blocks for `Task` and `MessageSubagent` already kept in a profile still read as before
  (`auto_review_views`, `auto_review_blocks.RETRIED_IN_ITS_RUN`).
