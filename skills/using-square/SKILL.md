---
name: using-square
description: "When the user wants to check Square locations, payments, orders, catalog items, customers, invoices, or create invoices, payment links, and catalog updates, read this before your first Square step."
requires_tools: [SearchAppActions, RunAppAction]
---

# Square

Use `SearchAppActions` with `app="square"` for exact action schemas and `RunAppAction` against the user's connected Square merchant account. Never ask for a Square access token in chat.

## Common workflows

1. **Locations and payments:** Call `list_locations`, `get_location`, and `list_payments` to inspect merchant sites, payout totals, card brands, and recent transactions.
2. **Orders and invoices:** Call `search_orders` with `location_ids` and `list_invoices` with `location_id` to review sales volume, fulfillment state, and unpaid balances.
3. **Catalog and customers:** Call `list_catalog_items` and `list_customers` to inspect product variations, pricing, and customer directory records.
4. **Approved merchant changes:** Use `create_invoice`, `create_payment_link`, or `update_catalog_item` only when the user explicitly requests the change; each runs behind an approval card.

## Boundaries

- Reads run immediately without approval.
- Writes (`create_invoice`, `create_payment_link`, `update_catalog_item`) affect live merchant records and customer-facing billing and always require explicit user approval first.
