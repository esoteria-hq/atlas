---
name: using-monday
description: "When the user wants monday.com work beyond one quick lookup: cleaning up a board's messy values or duplicates, turning a meeting into a new item, updating many items or columns, or a forecast from a board's deals, read this before your first monday.com step."
---

# Using monday.com

Load using-connected-apps for account selection, permission, pagination and outcome rules.
Atlas reaches monday.com through Hosted vendor MCP. The existing connection supplies authentication;
do not install another client or collect credentials to follow a source skill.

## Supported work

Inspect boards, groups, column types, users and existing items before creating/updating records. Encode column values according to the discovered tool schema and column metadata. Verify each changed item and dashboard independently; a board read does not authorize automations or workspace administration.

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
