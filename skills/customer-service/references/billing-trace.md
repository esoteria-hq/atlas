# Billing trace

Read-only toward every source. Each answer is a draft reply; sending it waits on its card. Never promise a fix date or sign in as the customer.

1. The account, email, billing customer id, invoice or charge, and dates. No strong id: ask for one.
2. Freshness: the latest record date per source. A newer invoice or screenshot from the user beats a stale source.
3. Credits: every grant with total, used, remaining, start, expiry, and parts.
4. Usage by day and type (covered by credits, included, paid), then top users or features. Aggregates first.
5. Money: invoices, line items, payments, refunds, balance changes. An invoice paid from a balance is not a card charge.
6. When credits ran out and what became billable. Usage billed while credits remained is a likely bug, say so.

"Who used up their credits": accounts at or over a grant's total, with the date each ran out.

Report: the answer in one line (expected, not expected, or unclear), then credits, usage, money, a dated timeline, the next step for a human, and stale-data caveats.
