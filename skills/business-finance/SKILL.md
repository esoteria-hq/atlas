---
name: business-finance
description: "When the user asks to send or chase an invoice, see which customers still owe them, reconcile Stripe payouts or bank deposits against the books, or fix records in QuickBooks or Xero, read this before you create, send or change anything in the books. Personal budgets and debt are financial-planning."
---

# Bookkeeping and Invoicing

## Establish the records

- Identify the company, currency, accounting period and whether the books use cash or accrual accounting. When a broad question leaves these open, ask for them together in one message.

- Find the records that govern each figure, such as the ledger, invoices, the payment processor and the bank. A card charge, its processor payout and the bank deposit can all describe the same sale.

## Reconcile the amounts

- Match records by ID, amount, currency and date. Account for fees, refunds, tax and settlement delays before comparing gross sales with net deposits, and use one reporting period and timezone throughout.

- Keep unmatched items visible and say what would resolve each one. Never post a balancing entry to hide an unexplained difference.

- Check that every report covers the requested period and accounting method before quoting it, and name any incomplete or paginated coverage.

## Invoice and collect

- Verify the customer, line items, unit prices, tax treatment, due date and payment terms. Creating a missing customer or product needs the user's agreement.

- Learn the app's document states before creating anything. Some apps make an invoice live the moment it is created, so for a draft-only request use a real draft state or prepare the invoice outside the books.

- Treat creating, sending, reminding, charging and refunding as separate actions, and show each one's exact recipient and content first. Read the record back after an uncertain response instead of trying again.

- In a connected finance app, find the action with `ListFinanceActions` and propose each change with `ProposeFinanceChange`: its Finance card shows the record and the change, and nothing happens until the user's yes. Say the card is waiting; never say it was done. Atlas never moves money between bank accounts.

- For overdue payments, start from the receivables aging summary and send reminders only to the customers the user picks. Send a reminder with `DraftExternalMessage`, or as the app's invoice email through `ProposeFinanceChange`.

## Report the result

- Return the reconciled totals, the unresolved differences and links to the records. Say whether each invoice is created, sent, paid or still processing.

- Report what the books show, and leave tax, legal, compliance and collections decisions to the user and their accountant.

## Available connectors

- QuickBooks (the `using-quickbooks` skill) for company details, customers, invoices, payments, aged receivables and profit and loss, and for creating and emailing invoices.

- Stripe (the `using-stripe` skill) for charges, refunds, disputes, invoices, payment links and subscriptions on a merchant account; payouts and fee reports are on the Stripe Dashboard.

- Google Sheets (the `using-google` skill) for a reconciliation worksheet or an exported ledger.

- Xero (the `using-xero` skill) for contacts, invoices, payments, aged receivables and profit and loss, and for creating and emailing invoices.

- Use `SearchAppActions` for other connected apps' operations, `AskToConnect` for apps the user could connect, and `Skill` to find related skills.

- If nothing here fits, search the apps Atlas can connect with `AskToConnect` and offer one; a hosted MCP server the user finds, they add on the Connectors page under Custom MCP connections (the `using-custom-mcp` skill).

### When available

- These work once the user connects them; `AskToConnect` with words shows which are connected and which can be.

- Mercury (the `using-mercury` skill) for reading business bank balances, transactions, statements and invoices; Atlas changes nothing there.

## Websites

- Use the business's existing accounting, processor or bank site with a computerUse Subagent through Task for a report, export or statement its connector lacks. Have the task save the file and report the period it covers.

- If the app's connection is failing, tell the user what to fix instead of using its site. A sign-in goes to the user with Take over (`RequestTakeOver`); download the file with `FetchPageFile`.

- [Square Dashboard](https://squareup.com/dashboard/) for sales, fees and payouts from Square.

- [FreshBooks](https://www.freshbooks.com/) for small businesses that already invoice there.

## Alternatives for better results

- Use bank statements, processor exports and invoice PDFs to fill gaps or to check the ledger independently.

- Prepare a reconciliation worksheet or a draft invoice when that answers the need without changing live records, and compare any proposed correction with the original before posting it.

- Suggest an accountant's review for tax treatment or year-end adjustments.
