# Shopify task procedures

## Store, catalog, and order reads

1. Call `SearchAppActions` with `app="shopify"` to confirm exact action schemas.
2. Call `get_shop`, `list_orders`, and `get_order` to inspect revenue, fulfillment status, and line items.
3. Call `list_products`, `get_product`, `list_collections`, `list_locations`, `list_inventory_levels`, `list_customers`, and `get_customer` for catalog, stock, and customer context.

## Approval-gated writes

1. Read the current order or product record before proposing a change.
2. Before running `create_draft_order`, `update_product`, or `cancel_order`, present exact targets and values through Atlas's action review and wait for explicit user approval.
