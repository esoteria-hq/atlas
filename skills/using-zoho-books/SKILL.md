---
name: using-zoho-books
description: "When the user wants Zoho Books work beyond one quick lookup: adding or updating a customer, drafting an invoice or estimate with items, taxes and currency, or revising a draft; every change needs the user's approval, read this before your first Zoho Books step. It cannot send or pay."
---

# Zoho Books

Discover supported operations with `ListFinanceActions` (`app: zoho_books`), read with
`RunFinanceRead`, and propose changes with `ProposeFinanceChange`. Select the requested account when
several are connected. Region, organization and current user are verified at setup; the
transport binds them to every operation. Credentials remain in the engine.

Read the customer and existing document before preparing changes. Use `items_list`,
`currencies_list` and `taxes_list` for actual IDs. Each line uses the customer's currency in
`unit_price: {amount_minor, currency}`; quantity is a positive integer. Clarify currency or tax
ambiguity before proposing a financial record. Every customer or document change waits for a
click-only Finance card. A draft creation is not an invoice send or a payment.

Only existing draft invoices and estimates can be edited. Changing a sent, paid or otherwise
final document is outside this connector's scope. List calls return one bounded page; follow
`page_context.has_more_page` with the same filters and incremented page. Explain truncation.

Successful changes are read back, including draft status. An unknown outcome requires checking
the actual record before trying again. Retain successful record IDs; never repeat a create to
resolve an uncertain receipt. Tax amounts computed by Books may differ from the displayed
pre-tax line subtotal. See `references/workflows.md` for drafting and recovery.
