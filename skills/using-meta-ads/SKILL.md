---
name: using-meta-ads
description: "When the user wants to review Meta Ads campaigns, ad sets, ads, performance insights, custom audiences, or pause/enable campaigns and adjust budgets, read this before your first Meta Ads step."
requires_tools: [SearchAppActions, RunAppAction]
---

# Meta Ads

Use `SearchAppActions` with `app="meta_ads"` for exact action schemas and `RunAppAction` against the user's connected Meta ad account. Never ask for a Meta Marketing API token in chat.

## Common workflows

1. **Account and campaign inspection:** Call `get_ad_account`, `list_campaigns`, `list_ad_sets`, and `list_ads` to inspect campaign hierarchy and delivery status.
2. **Performance insights:** Call `get_insights` with date presets or ranges and breakdowns to evaluate spend, ROAS, CPA, and CTR.
3. **Audiences:** Call `list_custom_audiences` to inspect targeting audiences.
4. **Approved campaign updates:** Use `pause_campaign`, `enable_campaign`, or `update_campaign_budget` only when explicitly requested; every write requires user approval on its card.

## Boundaries

- Reads run immediately without approval.
- Campaign status and budget mutations affect live ad spend and always require explicit user approval before running.
