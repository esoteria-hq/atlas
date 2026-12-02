---
name: using-pipedrive
description: "When the user wants Pipedrive work beyond one quick lookup: updating people, organizations or deals, moving deals between stages, lead labels, logging notes, tasks or activities, or recording a campaign, read this before your first Pipedrive step. It cannot delete or merge records."
requires_tools: [SearchAppActions, RunAppAction]
---

# Using Pipedrive

Load `using-sales-apis` and search `app: pipedrive` for the requested operation. Inspect person,
organization, deal, activity, pipeline/stage and custom-field metadata before edits. Prefer the
current v2 operation where available; some resources remain v1. Search returns the exact ID and
nested `parameters`/`body` schema, including version-specific field types and pagination.

The connected company host comes from sign-in; never supply another host or API key. Pipedrive
OAuth permissions are configured on Atlas's vendor app. A missing scope requires that app's
configuration to change before reconnecting; discovery alone does not grant it. New native
mutations wait for exact action review. Person title support can depend on contact sync.

Discover lead labels, notes, follow-up activities/tasks, existing user/team directories, mail,
record relationships and CRM reconciliation in addition to core record search/create/update.
Field/pipeline definitions are read-only. Workspace access changes, credentials, purchases,
schema changes and permanent record deletion/merge remain excluded, even when a vendor sales
write scope technically includes them. Relationship removal preserves the underlying records.

Use `EditCrmRecord` for its supported current-record edits and `RecordCampaignInCrm` for the retained
campaign's observed contacts and activity. Inspect vendor results and read back important writes;
an unknown result must reconcile before retry and never justifies repeating outreach.

Load using-connected-apps for shared account and outcome rules, and read references/workflows.md for the provider task procedure.
