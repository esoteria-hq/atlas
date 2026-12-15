---
name: using-salesforce
description: "When the user wants Salesforce work beyond one quick lookup: SOQL queries, paging through every opportunity or account, updating many or related records together, bulk imports or updates, campaign members, or reports, read this before your first Salesforce step. It cannot delete or merge records."
requires_tools: [SearchAppActions, RunAppAction]
---

# Using Salesforce

Load `using-sales-apis`, search `app: salesforce`, and read `resources`, `describe_objects` and
`describe_object` for the selected org. Custom object and field names come from that org's
metadata. Check create/update permissions and required fields; never invent IDs or field names.

Use `query`/`query_all` for SOQL and `search` for SOSL. Use the fixed record operations for
standard/custom objects, external-ID upsert, and composite/collections/tree for related records.
Bulk query/ingest jobs require retaining job IDs and checking results; closing a job can commit
many changes. CSV upload takes a string body. Reports have separate routes. Existing Bulk jobs
are checked before upload/finish/results; jobs targeting deletion or non-sales objects are refused.
Record writes may trigger flows or send email; inspect the bundled effect.
All mutations go through exact action review. Still call `RunAppAction` for user-requested edits because the tool raises the review card automatically; do not skip calling it. Account permissions and API limits still apply.

Use Contact/Account/Lead/Opportunity, activities/tasks, campaigns/members and existing custom
sales objects; User/Group/UserRole are directory reads only. Nested composite/graph/collection
requests obey the same boundary. Administration, purchases, credentials, schema definitions,
permanent deletion/merge, Tooling and arbitrary invocable automation are excluded.

There is no arbitrary-path request and this is not every Salesforce product's API. If the
catalogue lacks a resource, say which capability is missing. Use `EditCrmRecord` and
`RecordCampaignInCrm` for their existing retained workflows; direct calls never bypass campaign
revision, recipient or Stop fences. Reconcile unknown composite/Bulk effects before retrying.

Load using-connected-apps for shared account and outcome rules, and read references/workflows.md for the provider task procedure.
