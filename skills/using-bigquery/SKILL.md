---
name: using-bigquery
description: "When the user wants to inspect BigQuery datasets, browse table schemas, preview rows, check job history, or run read-only SQL queries, read this before your first BigQuery step."
requires_tools: [SearchAppActions, RunAppAction]
---

# BigQuery

Use `SearchAppActions` with `app="bigquery"` for exact action schemas and `RunAppAction` against the user's connected BigQuery project. Never ask for a Google OAuth token or Service Account JSON key in chat.

## Common workflows

1. **Discover datasets and tables:** Call `list_datasets`, then `list_tables` and `get_table` to inspect column schemas before writing SQL.
2. **Preview rows:** Call `list_table_data` with a small `max_results` when the user only needs sample rows.
3. **Run read-only SQL:** Call `query_readonly` with a single `SELECT`, `WITH`, `SHOW`, `DESCRIBE`, or `EXPLAIN` query. Use `dry_run=true` first on large tables to estimate scanned bytes, and keep `maximum_bytes_billed` tight.
4. **Inspect recent jobs:** Call `list_jobs` and `get_job` to check query status or bytes billed.

## Boundaries

- Every BigQuery action is strictly read-only. DML, DDL, scripting, and multi-statement queries are rejected before reaching Google.
- Respect the project's byte-scan cap and never attempt data exports or table mutations.
