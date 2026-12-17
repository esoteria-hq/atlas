# Plaid task procedures

## Account, balance, transaction, and portfolio inspection

1. Call `SearchAppActions` with `app="plaid"` to confirm exact action schemas.
2. Call `get_item` and `get_accounts` to inspect the linked institution and identify relevant `account_ids`.
3. Call `get_balances` for real-time balances and `list_transactions` with explicit `start_date` and `end_date` (`YYYY-MM-DD`), paginating with `count` (up to 500) and `offset` when needed.
4. For brokerage or debt questions, call `get_investments_holdings`, `list_investment_transactions` (with `start_date` and `end_date`), or `get_liabilities`.
5. Summarize figures clearly for the user without transmitting financial records to external services or exposing account/routing credentials.
