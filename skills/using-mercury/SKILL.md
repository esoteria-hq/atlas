---
name: using-mercury
description: "When the user wants Mercury information beyond one balance check: spend across accounts for a period, paging through every transaction, unusual charges, or reconciling against a list, read this before your first Mercury step. It is read-only: no transfers or payments."
---

# Using Mercury

Load using-connected-apps for account selection, permission, pagination and outcome rules.
Atlas reaches Mercury through Hosted Mercury MCP; read-only Atlas catalogue. The existing connection supplies authentication;
do not install another client or collect credentials to follow a source skill.

## Supported work

Use ListFinanceActions app=mercury then RunFinanceRead for supported accounts, transactions and recipients. Preserve account identity, date range, currency and pagination. No transfers, recipient changes or account administration are exposed; read-only reconciliation does not write accounting records.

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
