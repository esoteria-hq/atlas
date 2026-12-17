# Mixpanel task procedures

## Product analytics discovery and reporting

1. Call `SearchAppActions` with `app="mixpanel"` to confirm exact action schemas.
2. Call `list_top_events` to discover active event names and `list_funnels` to discover saved funnel IDs.
3. Call `query_segmentation` with `event`, `from_date`, and `to_date` (`YYYY-MM-DD`) plus optional `on`, `where`, `unit`, `type`, and `limit` (up to 100).
4. Call `query_funnel` (with `funnel_id`), `query_retention` (with `from_date` and `to_date`), or `query_insights` (with `bookmark_id`) for conversion, retention, and saved report analysis.
