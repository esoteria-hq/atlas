---
name: using-linear
description: "When the user wants Linear work beyond one quick lookup: turning notes into issues, changing owners, statuses or labels, commenting, creating or editing projects, or working out what is blocked across a project, read this before your first Linear step."
---

# Using Linear

Load using-connected-apps for account selection, permission, pagination and outcome rules.
Atlas reaches Linear through Linear GraphQL API through Atlas native tools. The existing connection supplies authentication;
do not install another client or collect credentials to follow a source skill.

## Supported work

Use SearchLinear, ReadLinearIssue and ReadLinearProject to resolve teams, projects, users and statuses. Use the corresponding CreateLinearIssue, EditLinearIssue, CreateLinearComment, CreateLinearProject or EditLinearProject only for supported requested changes. Resolve existing IDs before assigning an owner or state.

Read references/workflows.md for the task procedure. Discover the exact operation schema before
calling it and select the requested account. Describe missing capabilities honestly; guidance
cannot add a tool, grant or plan feature. Only tools offered in this run may execute.

## Results and repair

Keep native IDs, source/account identity, timestamps and any next-page or job handles. Separate
complete, partial and empty results. Read back a changed target or retain an authoritative
receipt before claiming completion. An uncertain write requires reconciliation before retry.

Use the returned distinction between reconnect, missing permissions, unavailable feature,
rate limit and temporary failure. Reconnecting does not repair a missing vendor app scope or
resource share by itself. Existing review, Compose and routine-source rules remain authoritative.
