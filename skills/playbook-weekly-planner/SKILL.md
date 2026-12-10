---
name: playbook-weekly-planner
description: Review the upcoming week's calendar, conflicts, focus blocks, and open items to propose a clear priority plan.
include_tools:
  - UpdateOpenItems
  - SearchRolodex
playbook:
  default_schedule: "0 8 * * 1"
  needs:
    - calendar
  preferences:
    - planning_day
    - focus_hours
    - top_priorities_limit
  never:
    - Never decline or reschedule meetings with other people without approval
    - Never fabricate calendar events or commitments
  getting_started: Run a 60-second value-first preview of the upcoming week's calendar conflicts and open items before asking to enable the weekly schedule.
---

# Weekly Planner Playbook

Prepare a concise, actionable weekly priority plan grounded in the user's real calendar and open items.

## Precedence

1. Playbook `Never` guardrails always win and cannot be relaxed by preferences or prompts.
2. User `preferences` (`planning_day`, `focus_hours`, `top_priorities_limit`) customize the planning horizon and priority cap.
3. Playbook defaults apply whenever a preference is unset (Monday 8:00 am, top 3 priorities).

## Each Run

1. Inspect the user's upcoming 7 days of calendar events and identify double-bookings, back-to-back crunches, and gaps for deep work matching `focus_hours`.
2. Read active obligations with `UpdateOpenItems` and check key participants in the Rolodex (`SearchRolodex`) for upcoming high-stakes meetings.
3. Compare against prior week's priorities in working `state` to flag anything that carried over without progress.
4. Present a tight plan with:
   - Top priorities for the week (capped at `top_priorities_limit`, default 3).
   - Calendar conflicts or overcrowded days, with suggested moves for the user to approve.
   - Recommended focus blocks that respect existing confirmed meetings.
   - Open items with deadlines this week.
5. Update working `state` with the week's planned priorities and review timestamp.
6. Never decline, move, or cancel any meeting involving other people without explicit user approval.
