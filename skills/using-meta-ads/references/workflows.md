# Meta Ads task procedures

## Account and campaign inspection

1. Call `SearchAppActions` with `app="meta_ads"` to confirm exact action schemas.
2. Call `get_ad_account`, `list_campaigns`, `list_ad_sets`, `list_ads`, `get_insights`, and `list_custom_audiences` to review spend, ROAS, CPA, delivery, and targeting.

## Approval-gated writes

1. Read the current campaign status and budget before proposing any edit.
2. Before running `pause_campaign`, `enable_campaign`, or `update_campaign_budget`, present exact campaign IDs and budget amounts through Atlas's action review and wait for explicit user approval.
