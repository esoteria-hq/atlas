---
name: using-stripe
description: "When the user wants Stripe work beyond one quick lookup: going through customers, invoices, subscriptions or payments for a period, a refund, cancelling a subscription, or another billing change, which needs the user's approval, read this before your first Stripe step."
---

# Using Stripe

Load using-connected-apps for account selection, permission, pagination and outcome rules.
Atlas reaches Stripe through Stripe REST API through Atlas finance operations. The existing connection supplies authentication;
do not install another client or collect credentials to follow a source skill.

## Supported work

Discover supported customer, invoice, subscription and payment operations with ListFinanceActions app=stripe. Preserve Stripe object IDs and currency minor units. Changes retain Finance review and idempotency receipts; refunds/cancellations may wait on provider approval. No secret-key collection or developer-app setup is needed for ordinary account work.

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
