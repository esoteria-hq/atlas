# Dataverse sales workflows

## Find sales records

1. Discover Dataverse operations and select the environment/account the user requested.
2. Read table and column metadata. Use the actual logical table and supported column names.
3. Call `query_records` with a small explicit `select`, structured filters and bounded page.
   Supported comparisons are `eq`, `ne`, `gt`, `ge`, `lt`, `le`. Text columns also support
   `contains`, `startswith`, `endswith`. Filters combine with AND.
4. Keep returned IDs and ETags. Continue with the returned opaque cursor and the same query
   while `has_more` is true. Do not claim an exhaustive result from a first page.
5. Explain when an environment lacks a table, a column is unsupported or the account lacks
   read access. Use the user's requested environment rather than silently switching one.

## Create a sales record

1. Inspect `get_columns` for the selected table, including its create flags and typed limits.
2. Query likely duplicate identifiers. Ask the user to resolve several matching records.
3. Call `create_record` with supported scalar `fields` only. Known sales columns include
   a lead's `subject`, `firstname`, `lastname`, `companyname`, `emailaddress1`, `telephone1`,
   `jobtitle`, `description`; contact names/contact details; account names/contact details;
   opportunity name/value/close estimate; task subject/schedule; and note subject/text.
   Inspect discovery for the exact current contract and metadata for the account's limits.
4. The transport returns the created record after reading it back. Check
   `verification.matches`. Retain the returned primary ID and actual values.
5. A failure after submission may leave a record already created. Query before retrying.

## Update an existing record

1. Resolve the exact record and read the fields being changed plus its primary ID.
2. Keep the returned `@odata.etag` unchanged. Call `update_record` with its ID, exact ETag
   and only the fields the user requested.
3. A `412` conflict means another change occurred. Read the current record and compare it
   with the user's requested change before trying a new update.
4. Check the transport's readback and `verification.matches`. Preserve discrepancies as
   discrepancies; an accepted write is not proof of the final requested values.

## Reconnect and scope

The user supplies the environment Web API endpoint and Microsoft Entra tenant UUID during
setup. Atlas uses its own registered confidential application and environment-specific
resource authorization. Credentials stay in Atlas's private transport. Valid user-level
authorization still respects Dataverse security roles and row/column access. Changing the
tenant or environment requires a new connection.

Only commercial Microsoft cloud environments are supported in this batch. Custom tables and
columns, choice/status transitions, record relationships, files and annotations attached to a
record, deletes, bulk imports, FetchXML, arbitrary OData, functions/actions and administrative
operations have no execution route here. Use the supported operation catalog as the boundary.
