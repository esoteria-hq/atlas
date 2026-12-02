---
name: using-expensify
description: "When the user wants Expensify information beyond one quick lookup: going through expense reports for a period, totals by policy or merchant, or missing receipts and mismatches, read this before your first Expensify step. It is read-only: it cannot submit, approve or edit."
---

# Using Expensify

Load using-connected-apps for account selection, permission, pagination and outcome rules.
Atlas reaches Expensify through Hosted Expensify MCP; read-only Atlas catalogue. The existing connection supplies authentication;
do not install another client or collect credentials to follow a source skill.

## Supported work

Use ListFinanceActions app=expensify then RunFinanceRead for supported reports and expenses. Preserve policy/report/expense IDs, status and date range. Do not claim submission, approval, reimbursement or edits; missing permissions or export content require a concrete repair.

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
