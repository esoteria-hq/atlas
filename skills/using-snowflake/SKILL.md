---
name: using-snowflake
description: "When the user wants to inspect Snowflake databases, schemas, tables, warehouses, or run read-only SQL queries, read this before your first Snowflake step."
requires_tools: [SearchAppActions, RunAppAction]
---

# Snowflake

Use `SearchAppActions` with `app="snowflake"` for exact action schemas and `RunAppAction` against the user's connected Snowflake account. Never ask for a Snowflake token or password in chat.

## Common workflows

1. **Explore objects:** Call `list_databases`, `list_schemas`, `list_tables`, and `describe_table` to inspect column names and types before querying.
2. **Check compute:** Call `list_warehouses` to verify available virtual warehouses.
3. **Run read-only SQL:** Call `query_readonly` with a single `SELECT`, `WITH`, `SHOW`, `DESCRIBE`, or `EXPLAIN` statement, applying `LIMIT` clauses to keep responses concise.

## Boundaries

- Every Snowflake action is strictly read-only. DML, DDL, `COPY`, `PUT`, `GET`, `CALL`, and multi-statement queries are rejected before reaching Snowflake.
- Never attempt credential or role modifications.
