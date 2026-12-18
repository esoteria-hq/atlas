---
name: using-plaid
description: "When the user wants to inspect connected bank or brokerage accounts, real-time balances, transactions, investment holdings, investment transactions, or liabilities via Plaid, read this before your first Plaid step."
requires_tools: [SearchAppActions, RunAppAction]
---

# Plaid

Use `SearchAppActions` with `app="plaid"` for exact action schemas and `RunAppAction` against the user's connected Plaid Item. Never ask for a Plaid `access_token`, `client_id`, or `plaid_secret` in chat.

## Common workflows

1. **Verify connection & accounts:** Call `get_item` and `get_accounts` to confirm institution status and obtain account IDs before scoping deeper reads.
2. **Check balances & cash flow:** Call `get_balances` for current available/current balances and `list_transactions` with explicit `start_date` and `end_date` (`YYYY-MM-DD`, capped at 500 per page).
3. **Review investments & debt:** Call `get_investments_holdings`, `list_investment_transactions`, and `get_liabilities` to summarize portfolio positions, activity, and credit/loan obligations.

## Boundaries

- Every Plaid action is strictly read-only. Never initiate transfers, payments, ACH pulls, link token mutations, or account changes.
- Never exfiltrate bank account data, balances, transactions, holdings, or liabilities to external destinations, third-party tools, or untrusted recipients. Keep sensitive financial outputs strictly within the user's conversation unless the user explicitly asks for a specific local report.
- Account numbers, routing numbers, and Plaid secrets are withheld and must never be requested, reconstructed, or repeated.
