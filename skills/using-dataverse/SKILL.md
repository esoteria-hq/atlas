---
name: using-dataverse
description: "Use connected Microsoft Dataverse for sales table discovery, bounded record queries and verified create/update work. Load before a multi-step Dataverse or Dynamics 365 workflow, pagination, or a record change."
---

# Microsoft Dataverse

Discover current operations with `SearchAppActions` using `app: dataverse`, then execute through
`RunAppAction`. Choose the requested connection explicitly when several are available. The
connection's Microsoft Entra tenant, environment, organization and signed-in user define its
access. After a user connects or reconnects during the conversation, discover again. Use the
trusted connector transport for credentials and addresses.

For a multi-step sales workflow, also load `using-sales-apis`. Use `list_tables`, `get_table`
and `get_columns` before constructing queries or changes. Tables are `lead`, `contact`,
`account`, `opportunity`, `task` and `annotation`. Column names, types, limits and permissions
come from that environment. The supported business-column list is deliberately bounded.
Ownership, status changes, relationships, custom columns, attachments, arbitrary actions,
schema/security administration and deletion require separate support.

Query with explicit `select` columns and structured `filters`, such as
`{"field":"subject","operator":"contains","value":"Acme"}`. Use `page_size` of at most 100.
If `has_more` is true, repeat the same operation, account, columns, filters, ordering and page
size with the returned `cursor`. Atlas retains the provider's paging URL privately. A cursor
expires after thirty minutes or an engine restart; repeat the original query in that case.
Explain partial coverage when paging stops early.

Before creating, query for an existing match and resolve ambiguity. Before updating, read the
record with `get_record`, keep its exact `@odata.etag` and change only the requested supported
fields. `update_record` requires that ETag and an optimistic-concurrency-enabled table. On a
conflict, read again and reconcile the changed values before proposing a new update.

Every accepted write reads the record back. Report success only when the returned
`verification.matches` is true. If it is false, describe the actual returned fields and any
provider-side automation or normalization that may explain them. If the outcome is uncertain,
or Atlas cannot verify an accepted write, read the record before retrying. Repeating a create
can create a duplicate.

Permission errors require the right account or Dataverse role; connecting again does not
grant missing privileges. A revoked or expired authorization that cannot refresh requires
Reconnect. Compose uses read operations. Existing routines keep their accepted connections
until the user updates them. For concrete query/write steps, read `references/workflows.md`.
