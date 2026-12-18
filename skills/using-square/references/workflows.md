# Square task procedures

## Locations, payments, orders, and catalog reads

1. Call `SearchAppActions` with `app="square"` to confirm exact action schemas.
2. Call `list_locations` first when you need valid `location_id` values for `search_orders`, `list_invoices`, or `list_payments`.
3. Call `get_location`, `list_payments`, `search_orders`, `list_catalog_items`, `list_customers`, and `list_invoices` to gather merchant context.

## Approval-gated writes

1. Read the target location, customer, order, or catalog item (including its current `version`) before proposing a write.
2. Before running `create_invoice`, `create_payment_link`, or `update_catalog_item`, present exact amounts, recipients, and item changes through Atlas's action review and wait for explicit user approval.
