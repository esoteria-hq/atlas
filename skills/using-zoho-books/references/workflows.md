# Customer and document workflows

For a new customer, search `customers_list` by name/email, identify the intended organization,
then propose `customer_create` with name and requested contact fields. Confirm the verified
customer ID from the result. `customer_update` changes the named customer's name and company
through its own Finance card. Changing existing contact-person email/phone lists is outside
this initial catalog; creating a customer can include a primary email and phone.

For an invoice or estimate, read the customer, inspect organization items/currencies/taxes and
prepare the requested lines. `invoice_create` takes customer_id, lines and optional date,
due_date, reference_number, notes and terms. `estimate_create` uses expiry_date instead of
due_date. Each line has item_id, optional description/quantity/tax_id and unit_price in minor
units. Supported quantities are whole positive numbers. The card shows a line subtotal before
Books computes taxes; the final verified document supplies its actual totals.

To revise a draft, read `invoice_get` or `estimate_get`, then propose `invoice_update_draft` or
`estimate_update_draft` with its ID and replacement lines. These operations retain the current
customer and currency. The engine refuses a draft that was sent or changed since the card.
Saving a draft explicitly suppresses send. Emails, payments, credits, banking, deletion,
finalization and automatic reminders are outside the supported catalog.

If a connection expires, reconnect the same organization and user. Permission errors require
the appropriate Books role/grants. If a write was accepted but verification failed, inspect
the saved document and report uncertainty until it is reconciled; another create can duplicate
the financial document. No script or CLI is needed for the registered REST operations.
