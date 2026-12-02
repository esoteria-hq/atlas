# The round starts Wake-ups

Status: accepted (2026-11-05). Amends
[Background work reports to a Coordinator](2026-10-31-background-work-reports-to-a-coordinator.md)
and [Atlas does rounds, not routines](2026-10-19-atlas-does-rounds-not-routines.md), following
[Jev's wake starts a Wake-up directly](2026-11-05-jevs-wake-starts-a-wake-up-directly.md). A
start for an item whose work is running is admitted and held since
[One run per Open item at a time](2026-11-15-one-run-per-open-item.md). Amended by
[The Round never reads money apps](2026-11-18-the-round-never-reads-money-apps.md): a Wake-up the
round starts, and work carrying on its card, never reaches the user's money apps unless the item
is the user's or they answer it.

When the hourly Round finds an Open item that needs work now, it starts the same Wake-up the
Decision model's yes starts (`StartWakeUp`, admitted through `event_dispatch.enqueue`): the chat's
instructions, a fresh look at what the Round read, the work Atlas may do, and its card straight to
Needs you. Nothing decides it a second time: the Round is the decision, as Jev's yes is. The
Wake-up names its Open item outright, and the engine refuses a start for an item that is closed,
paused, stopped, already being worked on or already started this round. A check set for a later
date ("look again Friday") stays the item's Open item check and still reports to the Coordinator.
The Round itself still acts on nothing and makes no card. No Decision model sits in front of it,
because the Round compares across all the items and reads the apps itself. Setting an item's check
to now from a round is refused, with a message to start a Wake-up instead.

Why: the trigger path moved to Jev's wake starting a Wake-up directly, so the Round was the last
place a finding went through a second decision. Its old hand-off (the item's Next check set to now,
an openItemCheck Subagent doing the work, the Coordinator deciding on its report) decided twice and
ran the work on different instructions from a Wake-up. The same news then reached the user by two
kinds of run depending on how Atlas noticed it: a CRM change the Round found, or an email Jev woke
Atlas for.

## Considered options

- **Keep Next check now, then the openItemCheck, then the Coordinator.** Rejected: one finding is
  decided twice, by two kinds of run, and the card reaches the user later.
- **Put Jev in front of the Round.** Rejected: Jev answers one change at a time, while the Round
  compares across items and reads the apps that tell Atlas nothing.

## Consequences

A Round's Wake-up card keeps `origin_kind` "event" and its Open item; "round" is recorded on the
observation it was admitted under (source `atlas.round`), which What Atlas did reads as origin
`atlas:round`. Adding "round" to the cards' `origin_kind` would mean changing the
`execution_cards` CHECK constraint, which breaks the previous release.
