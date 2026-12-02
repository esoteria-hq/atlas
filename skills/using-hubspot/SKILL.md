---
name: using-hubspot
description: "When the user wants HubSpot work beyond one quick lookup: updating contacts, companies or deals, moving deals through stages, finding duplicates, lists, imports or exports, logging notes, tasks or meetings, sequences, or sending email, read this before your first HubSpot step."
requires_tools: [SearchAppActions, RunAppAction]
---

# Using HubSpot

Load `using-sales-apis`, then search `app: hubspot` for the requested operation. Discover object
schemas/properties, pipelines and associations before changing records, including custom objects.
Search covers permitted sales records, associations, lists/tags, imports/exports, tasks/notes,
campaigns, email, conversations, sequence enrollment and communication preferences. Read existing
users/teams to assign owners. Administration, billing/purchases, credentials, schema/pipeline
definition writes, permanent deletion/merge and broad workflow activation are excluded.

Put path/query fields in `arguments.parameters` and the exact payload in `arguments.body`.
Read current values and preserve unrelated fields. Writes may trigger workflows or email: the
exact new native operation waits for action review. API refusal is authoritative; reconnect only
after the registered app's core and optional sales scopes are configured. Optional scopes keep
paid features from preventing basic CRM installation; the vendor can omit unavailable grants.
Never claim all HubSpot permissions are granted, or treat an opt-out as permission to resubscribe.

Use `EditCrmRecord` for its supported current-record edits and `RecordCampaignInCrm` for retained
campaign recording. A successful vendor write still needs readback or an authoritative receipt;
unknown results must reconcile before retry. Do not duplicate the campaign's contact/activity log.

Load using-connected-apps for shared account and outcome rules, and read references/workflows.md for the provider task procedure.
