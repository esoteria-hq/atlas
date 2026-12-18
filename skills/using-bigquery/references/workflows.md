# BigQuery task procedures

## Schema discovery and read-only SQL

1. Call `SearchAppActions` with `app="bigquery"` to confirm exact action schemas.
2. Call `list_datasets`, `list_tables`, and `get_table` to verify dataset names, table IDs, and column schemas before querying.
3. Call `list_table_data` with a small `max_results` when sampling rows without running a query job.
4. Call `query_readonly` with a single `SELECT`, `WITH`, `SHOW`, `DESCRIBE`, or `EXPLAIN` query; run with `dry_run=true` first on large tables to estimate scanned bytes and keep `maximum_bytes_billed` bounded.
5. Call `list_jobs` and `get_job` to inspect recent query runs and bytes billed.
