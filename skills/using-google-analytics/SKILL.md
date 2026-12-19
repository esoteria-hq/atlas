---
name: using-google-analytics
description: "When the user wants to inspect Google Analytics (GA4) properties, traffic reports, real-time active users, dimensions, metrics, or key events, read this before your first GA4 step."
requires_tools: [SearchAppActions, RunAppAction]
---

# Google Analytics

Use `SearchAppActions` with `app="google_analytics"` for exact action schemas and `RunAppAction` against the user's connected GA4 property. Never ask for an OAuth token or Service Account JSON key in chat.

## Common workflows

1. **Discover property schema:** Call `list_account_summaries`, `get_property`, `get_metadata`, and `list_key_events` to verify available dimensions, metrics, and conversions.
2. **Run reports:** Call `run_report` with explicit date ranges, metrics, and dimensions for historical performance.
3. **Check live traffic:** Call `run_realtime_report` for current active users and top pages.

## Boundaries

- Every Google Analytics action is strictly read-only. Never attempt property configuration edits or deletions.
