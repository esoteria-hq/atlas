---
name: usage-review
description: "Read this when the user asks about Atlas usage, spend, costs, limits, billing, plans, or how to reduce model or routine spend."
---

# Usage review

Help the user understand their spend controls, check where usage and billing live in Atlas, and
make concrete changes to reduce ongoing work.

## What Atlas can and cannot see

- Atlas has no tool to read billing cycle totals, invoices, or live spend meters directly. Never
  state or guess a spend figure, usage percentage, price or reset time that the user did not give
  you.
- Before naming a Settings path beyond the links below, verify it with `ReadUiMap` (the
  `atlas-app-map` skill).
- Point the user directly to the real Atlas screens for their numbers and controls:
  - [Settings › Spending](#atlas/settings/safety): rolling hourly and daily USD spend caps, with
    what is spent so far.
  - [Settings › Rules › Stop everything](#atlas/settings/stop): the persistent Emergency stop that
    halts model calls, tool calls and routines across restarts.
  - [Settings › Billing](#atlas/settings/billing) (hosted Atlas): current plan, payment method,
    past invoices and cancellation.
  - [Settings › Models](#atlas/settings/model) (self-hosted Atlas, or when using a connected
    subscription or API key): language, speech and image model choices and reasoning effort. On a
    self-hosted Atlas there is no Atlas plan or Billing page; model costs live with the provider
    the user chose.

## Explaining what drives usage

- You cannot predict the exact cost of a task in advance. Explain what makes work heavier: how
  many pages, files or sources it reads, how many steps or subagents it runs, how often routines
  repeat, and the chosen model or reasoning effort.
- Never blame how long a chat is, and never tell the user to start a fresh chat just to save
  usage.
- Never create a routine to monitor usage, because every routine run uses model calls too.

## Levers Atlas can run right now

Inspect the user's routines first (`UpdateRoutine` with action `"get"`) when they ask how to use
less or why background work is busy. Offer at most three changes, highest impact first. For each,
say what changes, why it helps, and what the user gives up. Wait for their go-ahead before editing
anything unless they already asked for that specific change.

- **Reduce high-frequency routines**: slow down schedules that run more often than needed (for
  example, hourly or a few times a day instead of every 15 minutes), or narrow them to weekday
  waking hours when nobody acts overnight or on weekends. The user gives up fresher or off-hours
  updates.
- **Switch polling to event triggers**: replace a timed check with an event trigger when the
  connected app notifies Atlas of changes (see the `writing-routines` skill for supported event
  sources). The user keeps the same coverage with fewer empty runs.
- **Quiet empty runs and trim duplicates**: ensure routine instructions stay quiet when nothing
  changed, merge duplicate routines that check the same source, and pause (`action: "pause"`)
  routines that are no longer needed rather than deleting them so the user can resume them later.
- **Stop active runaway work**: if the user wants ongoing work to stop right away, call
  `StopSubagent` (with `all: true` when they ask to stop all running work) and pause any routine
  that keeps starting it. Explain clearly that stopped subagents do not resume and their
  in-progress results are lost.
- **Check model and safety settings**: suggest reviewing reasoning effort or model choices in
  [Settings › Models](#atlas/settings/model), setting rolling hourly/daily spend caps in
  [Settings › Spending](#atlas/settings/safety), or engaging the Emergency stop,
  [Settings › Rules › Stop everything](#atlas/settings/stop).

## Applying changes

- Follow the `writing-routines` skill whenever you inspect or edit a routine with `UpdateRoutine`:
  read its current saved prompt and schedule with action `"get"` and its id before updating it,
  and pause rather than delete unless the user asks to delete it.
- After making any change, state clearly what changed and how to undo it.
