---
name: using-mixpanel
description: "When the user wants to inspect Mixpanel product analytics, top events, event segmentation, funnels, retention cohorts, or saved Insights reports, read this before your first Mixpanel step."
requires_tools: [SearchAppActions, RunAppAction]
---

# Mixpanel

Use `SearchAppActions` with `app="mixpanel"` for exact action schemas and `RunAppAction` against the user's connected Mixpanel project. Never ask for a Mixpanel Service Account Secret or API credentials in chat.

## Common workflows

1. **Discover active events & funnels:** Call `list_top_events` and `list_funnels` to confirm exact event names and numeric `funnel_id` values before querying metrics.
2. **Analyze usage & conversions:** Call `query_segmentation` with an exact `event` and `from_date`/`to_date` (`YYYY-MM-DD`), or `query_funnel` with a `funnel_id` and date range.
3. **Inspect retention & Insights:** Call `query_retention` for cohort retention trends and `query_insights` with a saved report's `bookmark_id`.

## Boundaries

- Every Mixpanel action is strictly read-only over the Query API. Never attempt event ingestion, profile writes, schema edits, or project configuration changes.
