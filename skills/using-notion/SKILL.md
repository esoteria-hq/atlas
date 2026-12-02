---
name: using-notion
description: "When the user wants Notion work beyond reading one page: querying a database with filters, paging through every row, adding meeting notes or tasks, updating a row's properties, or a plan from several pages; only pages shared with Atlas are reachable, read this before your first Notion step."
---

# Using Notion

Load using-connected-apps for account selection, permission, pagination and outcome rules.
Atlas reaches Notion through Notion REST API using the connected integration grant. The existing connection supplies authentication;
do not install another client or collect credentials to follow a source skill.

## Supported work

Use SearchNotion, ReadNotionPage, ListNotionBlocks and FindNotionRows before CreateNotionPage, AppendNotionPage or EditNotionPage. Only shared pages/data sources are accessible. Preserve page, block and database/data-source identities exactly as the tool schema expects. A 404 can mean an unshared resource.

Read references/workflows.md for the task procedure. Discover the exact operation schema before
calling it and select the requested account. Describe missing capabilities honestly; guidance
cannot add a tool, grant or plan feature. Only tools offered in this run may execute.

## Results and repair

Keep native IDs, source/account identity, timestamps and any next-page or job handles. Separate
complete, partial and empty results. Read back a changed target or retain an authoritative
receipt before claiming completion. An uncertain write requires reconciliation before retry.

Use the returned distinction between reconnect, missing permissions, unavailable feature,
rate limit and temporary failure. Reconnecting does not repair a missing vendor app scope or
resource share by itself. Existing review, Compose and routine-source rules remain authoritative.
