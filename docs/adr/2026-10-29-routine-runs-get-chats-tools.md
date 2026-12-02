# Routine runs get chat's tools

A saved routine's run gets the tools a chat run gets, defined from the chat toolset in
`atlas/tools/toolsets.py` so the two can't drift, less what needs the user there at that moment
(`ask_user`, `ask_to_connect`, `browser_ask_user`) and reading a chat's work to repeat it
(`routine_source`), plus its run controls (`routine_progress`, `proactive_result`); it manages
routines, its own included, with chat's `routine` tool
([Routines save without a yes](2026-10-29-routines-save-without-a-yes.md)). Nothing
narrows a routine to the tools, accounts or Mac connectors it listed when it was saved:
`routine_reach` is gone, no run reads a stored `allowed_tools` list, and saving no longer checks a
routine's listed tools against the toolset; a routine now names no tools or accounts at all
([A routine is four fields](2026-10-29-a-routine-is-four-fields.md)). An Open item's check keeps the proactive toolset and
may still ask.

A run got 196 of chat's 247 tools, and a routine Atlas made was locked further to what it listed
when saved, so "every Monday find 10 fintech prospects and put them in a sheet" worked in chat and
failed as a routine, and the same request behaved differently depending on who saved it. Anything
the user can ask once they can now ask on a schedule.

`routine_source` is left out with the three because it too needs the user there: it reads
finished work in the user's own conversation to turn their "repeat this" into a routine, asks them
which task when that is unclear, and is refused outside their chat, Compose and card discussions.
A routine's run has no such conversation and no one to ask, so offering it would only offer a
refusal.

The trade-off: a run woken by outside text (an email, someone else's Slack message, a webhook) can
now read any account the user connected, not only the ones its routine named, and that text is
still only data in the run. What it may do outside Atlas has not widened: every send, share and
campaign still waits on its card, money (`finance_buy`, `sales_quote`, Atlas's paid lookups) and
launches still raise their click-only card, and the authority a run carries
(`docs/adr/2026-10-15-requests-authorize-ordinary-work.md`) is unchanged. A routine change from
an outside-woken run waits for the user's Allow once on a card
(`.scratch/routines-rework/issues/06-runs-manage-routines.md`).

Amended by `2026-10-29-auto-review-checks-actions-under-a-code-floor.md`: a saved routine's run sends the way a chat does, so an email or Slack message may go direct, checked by Auto Review, instead of waiting on its card; and a launch's card is no longer click-only (only money, credits, Sales quotes and "Add rule?" cards are, `atlas/approvals/approval_authority.py`).

This drops the tool-and-account reach a routine's scope carried in
`docs/adr/2026-10-13-atlas-schedules-routines-from-any-work.md` ("retains its originating task and
scope" now means its authority, not its tools) and the exact tools finite campaign routines were
admitted with in `docs/adr/2026-10-14-campaign-activity-keeps-the-selected-crm-current.md`, and
extends "in chat" in `docs/adr/2026-10-12-files-reach-the-whole-mac-at-the-reps-request.md` to the
routines the user sets up: a routine is their request on a schedule. Public
research kept its own fence here (a routine's paid research sources, feeds and LinkedIn targets
were the ones it accepted) until [A routine is four fields](2026-10-29-a-routine-is-four-fields.md) removed it, keeping only LinkedIn's exact targets, now named
in the instruction.

## Considered options

- **Keep the reach and list more tools.** Rejected: each new task shape needs another tool on the
  list, and the list goes stale as connectors' tools change.
- **Give runs every chat tool, routine management included, at once.** Rejected when this was
  decided: a run that can save routines needed the guard that turns an outside-woken change into a
  card, which ticket 06 then built with the `routine` tool.
