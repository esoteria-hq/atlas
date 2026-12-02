# Long tasks are guarded as Hermes guards them

Status: accepted.

A task resumes itself every 90 main model calls with no outer limit, and the compaction spec said
long running time alone is never a reason to pause, so a task could run for thousands of calls
without the rep knowing. Loop detection paused the whole task at the third byte-identical repeat,
which missed searches reworded each time and caught honest polling. We copy Hermes (commit
`517b5e1`) rather than invent guards, because long work has to be trusted:

- **Check-in.** After the slice that passes 500 main model calls since the rep last sent a message
  or pressed Continue, the slice's closing call is Hermes's wrap-up request (summarize what was
  found and done so far, no tools; `agent/iteration_budget.py`, `agent/turn_failure_copy.py`).
  Its answer is shown in the session and saved as the task checkpoint, and the task waits as
  needs you with Continue. Chat, Compose, routines and events all check in; a routine's shows on
  Approvals. It is not a spending limit. A subagent never checks in with the rep: as Hermes's
  delegated children do, it has its own limit (250 main model calls since its assignment or the
  parent's last direction to it), then wraps up and reports back to the agent that assigned it.
- **Loops.** Hermes's thresholds and texts from `agent/tool_guardrails.py`: a note on the 2nd
  identical result, the 5th repeat refused (Atlas is told why and works another way), pollers
  exempt. The existing task pause stays only for when Atlas keeps repeating after a refusal.
- **Searches.** Hermes's cap of 50 `web_search` calls per run, counted per slice.

Deliberate differences:

- Hermes refuses repeats only in unattended runs and only warns in live chat, assuming a person is
  watching. Atlas refuses in every run, because a rep usually sends a long request and walks away
  while slices carry on by themselves.
- Hermes's counts last one turn; Atlas's last from the rep's latest direction across slices, so a
  search repeated slice after slice is still caught. A call that changes something (a Notepad page
  written, the to-do list updated) therefore resets the same-result counts as well as the failure
  counts Hermes resets, so rereading an unchanged plan after real work is never taken for a loop.
- Repeated failed navigation has a two-attempt ceiling (or a lower configured repeat limit).
  A successful navigation is a read, so it does not reset failures for another URL. Live CRM
  acceptance exposed repeated failed pages interleaved with successful vendor pages; resetting
  every failure on navigation allowed the loop to continue. Actual changes and a fresh direction
  still allow a new attempt. Other tools retain Hermes's thresholds.

## Considered Options

- No outer limit (the earlier rule): rejected, because nothing stopped a runaway task short of
  Stop, and nobody was watching.
- A dollar cap: rejected again; spending is recorded, never capped.
- Check in after 10 slices (900 calls): rejected for Hermes's proven 500.
- Detect reworded searches by comparing their meaning: deferred; Hermes's plain count catches the
  runaway case without a judge.
