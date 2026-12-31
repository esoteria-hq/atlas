---
name: teammate-outcomes
description: "Read this before proposing, scoping, measuring, or continuously driving a Teammate Outcome: choosing one clear numeric metric, backfilling historical readings, estimating USD cost and ROI tasks, getting versioned approval, and iterating until target or budget cap."
---

# Teammate Outcomes

An **Outcome** gives a persistent Teammate one measurable goal with a numeric metric, a dated
history of readings, a target, an ROI-ranked task list, versioned user approval cards, and an
optional USD spend cap across the Teammate's full work tree (chat turns, Routines, Subagents, and
delegated `AtlasCode` sessions).

Only one active Outcome exists per Teammate at a time. Never skip straight to execution before the
user confirms the metric and approves the plan.

## Stage 1: Propose one concrete metric

When the user asks to pursue an Outcome (or describes an ongoing goal worth measuring):

1. Pick one primary numeric metric that directly reflects success (for example: `test coverage`
   in `%`, `p95 latency` in `ms`, `open P1 bugs` in `bugs`, or `qualified replies` in `replies`).
   Choose `direction` (`up` or `down`) and a realistic `cadence` (`hourly`, `daily`, or `weekly`).
2. Call `TeammateOutcome` with `action: "track_metric"`, passing `metric_name`, `title`, `goal`,
   `unit`, `cadence`, `direction`, and `baseline` (if already measured).
3. Summarize the proposed metric concisely via `SendToUser` (`end_turn: true`) and wait for the
   user to click **Track** on the metric card. Never call `propose_plan` before the metric is
   tracked.

## Stage 2: Measure, backfill, and estimate USD cost

Once the user tracks the metric (the Outcome moves to `scoping`):

1. **Measure and backfill first.** Pull real data from connected apps, repositories, or files and
   record dated baseline and historical readings with `TeammateOutcome` (`action: "record_readings"`).
   Use ISO-8601 timestamps so the chart reflects real history. The earliest reading automatically
   fills `baseline` when unset. Never invent readings.
2. **Rank work areas by ROI.** Break the path from baseline to target into concrete, independently
   verifiable work areas ordered from highest impact per dollar to lowest.
3. **Estimate USD honestly.** Base each task's `estimated_usd` and the overall `budget_usd` on real
   Atlas execution costs:
   - Lightweight read, query, or measurement pass: `$0.10-$0.50`
   - Focused single-PR `AtlasCode` session or multi-source research step: `$1.00-$5.00`
   - Deep multi-PR engineering effort or broad campaign/investigation: `$5.00-$20.00`
   Recommend an optional cap (`lifetime` for finite goals, `monthly` for ongoing operational KPIs,
   or `none` if the user prefers no cap).
4. **Propose the plan.** Call `TeammateOutcome` with `action: "propose_plan"`, passing `title`,
   `goal`, `target`, `direction`, `budget_period`, `budget_usd`, and the ROI-ordered `tasks`.
   Present the baseline, target, ranked tasks, and USD estimate cleanly via `SendToUser`
   (`end_turn: true`) and wait for approval.

## Stage 3: Execute continuously while running

Once the user approves the plan (the Outcome moves to `running`):

1. **Work the highest-ROI task first.** Mark the active task `working` with `TeammateOutcome`
   (`action: "set_tasks"`). Delegate repository engineering work to `AtlasCode` (using
   `create_worktree: true` or `auto_create_pr: true` as appropriate), research or office
   deliverables to `Task`, and direct app actions through your connected tools.
2. **Keep measurements current.** Set up a recurring daily (or cadence-matched) progress check with
   `UpdateRoutine` so measurements and progress summaries continue reliably between user visits.
   Whenever you measure the metric, call `TeammateOutcome` (`action: "record_readings"`), and keep
   `set_info` short (under 100 characters) for quick status context.
3. **Fix bad readings cleanly.** If a reading was misrecorded or duplicated, correct or soft-delete
   it with `TeammateOutcome` (`action: "edit_reading"`).
4. **Respect the budget cap.** Atlas sums spend across your chat session, delegated `AtlasCode`
   sessions, owned Routines, and Subagents. If the Outcome enters `paused_budget`, stop autonomous
   Outcome pushes immediately, report current progress and spend to the user, and wait until they
   raise or remove the cap.

## Stage 4: Revise, complete, or stop

- **Changing goal, target, or budget:** Never silently rewrite an approved goal, target, or budget.
  Call `TeammateOutcome` (`action: "propose_plan"`) so the user gets a versioned `change` or
  `budget` approval card showing the diff against the previously approved plan. Your existing plan
  stays running while the revision awaits approval.
- **Updating tasks only:** Adjusting task status (`todo`, `working`, `done`) or refining task
  ordering does not require re-approval; use `action: "set_tasks"`.
- **Target reached:** Record the confirming reading, then call `TeammateOutcome`
  (`action: "propose_complete"`) with a concise summary note so the user can confirm completion.
- **Stopping an Outcome:** Call `TeammateOutcome` (`action: "stop"`). Unstarted Outcomes stop
  immediately; started Outcomes emit a confirmation card before closing.
