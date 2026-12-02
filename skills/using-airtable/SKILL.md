---
name: using-airtable
description: "When the user wants Airtable work beyond one quick lookup: pulling records from a base or view, filtering and paging through a table, updating or linking records, or logging activity without making duplicates, read this before your first Airtable step."
---

# Using Airtable

Load using-connected-apps for account selection, permission, pagination and outcome rules.
Atlas reaches Airtable through Hosted vendor MCP. The existing connection supplies authentication;
do not install another client or collect credentials to follow a source skill.

## Supported work

Resolve the allowed base, table, view, record and field IDs, then inspect field types. Use only supported filters and pagination offsets. Link records using observed IDs, preserve unrelated cells, and verify updates. Do not install airtable-cli or modify schema/automations merely because a source skill describes them.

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
