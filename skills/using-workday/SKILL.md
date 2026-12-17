---
name: using-workday
description: "When the user wants to look up Workday workers, their own worker profile, time-off entries, organizations, or job requisitions, read this before your first Workday step."
requires_tools: [SearchAppActions, RunAppAction]
---

# Workday

Use `SearchAppActions` with `app="workday"` for exact action schemas and `RunAppAction` against the user's connected Workday tenant. Never ask for a Workday access token in chat.

## Common workflows

1. **Worker directory lookup:** Call `get_current_worker`, `list_workers`, and `get_worker` to inspect worker profiles, titles, and reporting lines.
2. **Time off and organizations:** Call `list_time_off_entries` (optionally scoped to a worker and date range) and `list_organizations` to review leave schedules and org structure.
3. **Recruiting visibility:** Call `list_job_requisitions` to inspect open or historical requisitions.

## Boundaries

- Every Workday action is strictly read-only. Never attempt to edit worker records, submit time-off requests, or modify organizations or requisitions.
