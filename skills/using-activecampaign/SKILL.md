---
name: using-activecampaign
description: "When the user wants ActiveCampaign contacts, tags, lists, deals, pipelines, campaigns, or automations, read this before your first ActiveCampaign step."
---

# Using ActiveCampaign

Load using-connected-apps for account selection, permission, pagination and outcome rules.
Atlas reaches ActiveCampaign through the user's own ActiveCampaign MCP server address with OAuth.
The existing connection supplies authentication; do not install another client or collect
credentials to follow a source skill.

## Supported work

Read contacts, tags, lists, custom fields, deals, pipelines, campaigns, and automations through
`SearchAppActions` and `RunAppAction` using the stable app identifier `activecampaign`. Contact,
deal, tag, and list updates wait for the required review rules, and sending or scheduling
campaigns/broadcasts always requires explicit approval.

Read `references/workflows.md` for the task procedure. Discover the exact operation schema before
calling it and select the requested account. Describe missing capabilities honestly; guidance
cannot add a tool, grant or plan feature. Only tools offered in this run may execute.

## Results and repair

Keep native IDs, source/account identity, timestamps and any next-page handles. Separate complete,
partial and empty results. Read back a changed target or retain an authoritative receipt before
claiming completion. An uncertain write requires reconciliation before retry.

Use the returned distinction between reconnect, missing permissions, unavailable feature, rate
limit and temporary failure. Existing review, Compose and routine-source rules remain authoritative.
