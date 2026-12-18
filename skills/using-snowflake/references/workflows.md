# Snowflake task procedures

## Metadata inspection and read-only SQL

1. Call `SearchAppActions` with `app="snowflake"` to confirm exact action schemas.
2. Call `list_databases`, `list_schemas`, `list_tables`, `describe_table`, and `list_warehouses` to confirm target objects and compute before querying.
3. Call `query_readonly` with a single `SELECT`, `WITH`, `SHOW`, `DESCRIBE`, or `EXPLAIN` query and apply a `LIMIT` clause for concise results.
