---
name: using-zoho-crm
description: "When the user wants Zoho CRM work beyond one quick lookup: adding a lead without duplicates, updating many leads, contacts, accounts or deals, moving deals through stages, follow-up tasks and notes, or paging through every record, read this before your first Zoho CRM step."
---

# Zoho CRM

For multi-step sales work, load `using-sales-apis`, then discover the exact operations with
`SearchAppActions` (`app: zoho_crm`). Execute with `RunAppAction`. Select the requested
connection when more than one is available. Organization and current user are verified during
OAuth; region and grants come from that connection. Never collect tokens or change API hosts.

Use `list_modules` and `list_fields` before writing organization-specific fields. API names,
required fields, picklist values and permissions vary. Search for existing records before
creating; ask when several records match. For updates, read the record first, change only the
requested fields and retain its ID. The catalog covers leads, contacts, accounts, deals, tasks
and notes; it does not expose arbitrary modules, deletion, schema or administration.

Batch create/update can return mixed success. Inspect every record's status/code, retain each
successful ID and explain failures. Never retry the entire batch. Read back changed fields
before claiming the requested outcome. Atlas suppresses write-triggered workflows through the
supported trigger option; organization-side automation and validation may still apply.

Follow `info.more_records` and `info.next_page_token` using the same list operation and filters.
A first page is not an exhaustive result. Permission errors require the correct account/grants;
reconnecting cannot grant privileges the user lacks. See `references/workflows.md`.
