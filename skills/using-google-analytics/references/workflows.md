# Google Analytics task procedures

## Property inspection and GA4 reporting

1. Call `SearchAppActions` with `app="google_analytics"` to confirm exact action schemas.
2. Call `list_account_summaries`, `get_property`, `get_metadata`, and `list_key_events` to verify property IDs, valid dimensions, metrics, and conversion events.
3. Call `run_report` with explicit date ranges, dimensions, and metrics for historical analysis, and `run_realtime_report` for live visitor snapshots.
