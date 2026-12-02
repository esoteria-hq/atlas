---
name: using-quickbooks
description: "When the user wants QuickBooks work beyond one quick lookup: going through invoices, customers, vendors or payments, reconciling a period's reports, or editing an invoice or customer (needs the user's approval), read this before your first QuickBooks step."
---

# Using QuickBooks

Load using-connected-apps for account selection, permission, pagination and outcome rules.
Atlas reaches QuickBooks through QuickBooks Online accounting REST API. The existing connection supplies authentication;
do not install another client or collect credentials to follow a source skill.

## Supported work

Select the correct company/realm and discover supported accounting operations through ListFinanceActions app=quickbooks. Resolve customer/vendor/account IDs and current SyncToken before an allowed update. Accounting access does not grant QuickBooks Payments. Preserve tax, line items and currency rather than reconstructing an invoice from a preview.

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
