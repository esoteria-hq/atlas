---
name: using-apollo
description: "When the user wants Apollo work beyond one quick lookup: finding prospects, building a list, getting work emails (spends the user's Apollo credits), updating contacts, accounts or deals, adding people to a sequence, or analytics, read this before your first Apollo step."
---

# Using Apollo

Load `using-sales-apis` for capabilities beyond the retained-list workflow below. Search
`SearchAppActions` with `app: apollo` to read the connected server's complete tool list, then
call its exact tool ID and original input schema through `RunAppAction`. This includes whatever
record, sequence, email, task, report and account tools the server actually exposes. New generic
Apollo effects wait for exact review. New consent requests sales scopes for contacts/accounts,
deals/tasks, lists/tags, sequences/enrollment/stopping, messages/sends, existing senders, directory
and field reads, analytics and enrichment. Existing connections may need reconnect. Purchases,
credentials, workspace administration, schema writes and agent-task delegation are excluded.

1. Use FindApolloProspects for supported discovery and prospect_list operations for actual retained rows. Discovery is distinct from retrieving emails.
2. Use FindApolloEmails for the selected list/account and requested count. Apollo work emails consume the user's own credits; bulk matches may be partial. Phone delivery requiring an unconfigured callback is unavailable.
3. Read result status and provenance; a found email is not automatically verification or fit. Research and sending can use another eligible preferred provider.

Honor the user's chosen account/provider, use current tool schemas and obey runtime permission/outcome checks. Multiple workflow results need separate evidence; missing capability stays missing. The user's own credits are not Atlas dollar charges. Atlas's own service can do a step this tool can't, or has no credits left for, only where it is offered for this user, on a Quote card, never as a silent replacement.

Load using-connected-apps for shared account and outcome rules, and read references/workflows.md for the provider task procedure.
