---
name: using-shopify
description: "When the user wants to check Shopify store info, orders, products, customers, inventory levels, collections, or draft/update store records, read this before your first Shopify step."
requires_tools: [SearchAppActions, RunAppAction]
---

# Shopify

Use `SearchAppActions` with `app="shopify"` for exact action schemas and `RunAppAction` against the user's connected Shopify store. Never ask for a Shopify Admin API token in chat.

## Common workflows

1. **Store and order lookup:** Call `get_shop`, `list_orders`, and `get_order` to inspect revenue, fulfillment status, and line items.
2. **Catalog and inventory:** Call `list_products`, `get_product`, `list_collections`, `list_locations`, and `list_inventory_levels` to check stock and pricing.
3. **Customers:** Call `list_customers` and `get_customer` to review order history.
4. **Approved store changes:** Use `create_draft_order`, `update_product`, or `cancel_order` only when the user explicitly requests the change; each runs behind an approval card.

## Boundaries

- Reads run immediately without approval.
- Writes (`create_draft_order`, `update_product`, `cancel_order`) mutate live store state and always require explicit user approval first.
