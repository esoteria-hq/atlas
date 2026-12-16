---
name: using-google-ads
description: "When the user wants to review Google Ads campaigns, ad groups, keywords, performance metrics, run read-only GAQL queries, or pause/enable campaigns and adjust budgets, read this before your first Google Ads step."
requires_tools: [SearchAppActions, RunAppAction]
---

# Google Ads

Use `SearchAppActions` with `app="google_ads"` for exact action schemas and `RunAppAction` against the user's connected Google Ads customer account. Never ask for OAuth tokens or Developer Tokens in chat.

## Common workflows

1. **Account and campaign review:** Call `list_accessible_customers`, `get_customer`, `search_campaigns`, and `get_campaign_metrics` to review spend, clicks, impressions, and conversions.
2. **Granular inspection:** Call `search_ad_groups`, `search_keywords`, or `search_gaql` (read-only `SELECT` GAQL) for custom breakdowns.
3. **Approved campaign updates:** Use `pause_campaign`, `enable_campaign`, or `update_campaign_budget` only when explicitly requested; every write requires user approval on its card.

## Boundaries

- Reads run immediately without approval.
- Campaign status and budget changes affect live ad spend and always require explicit user approval before running.
