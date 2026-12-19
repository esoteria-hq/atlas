# Google Ads task procedures

## Account and campaign inspection

1. Call `SearchAppActions` with `app="google_ads"` to confirm exact action schemas.
2. Call `list_accessible_customers`, `get_customer`, `search_campaigns`, `get_campaign_metrics`, `search_ad_groups`, and `search_keywords` to inspect spend, clicks, conversions, and status.
3. Call `search_gaql` with a read-only `SELECT` GAQL query for custom slices.

## Approval-gated writes

1. Read the current campaign status and budget before proposing any edit.
2. Before running `pause_campaign`, `enable_campaign`, or `update_campaign_budget`, present exact campaign IDs and budget amounts through Atlas's action review and wait for explicit user approval.
