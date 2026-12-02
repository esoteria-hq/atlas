---
name: using-todoist
description: "When the user wants Todoist work beyond one quick lookup: planning tasks across projects, rescheduling or completing several to-dos, recurring tasks, deadlines, labels or sections, read this before your first Todoist step."
---

# Using Todoist

Load using-connected-apps for account selection, permission, pagination and outcome rules.
Atlas reaches Todoist through Hosted vendor MCP. The existing connection supplies authentication;
do not install another client or collect credentials to follow a source skill.

## Supported work

Resolve project, section, label and task IDs before updates. Preserve timezone, due-date versus deadline semantics and recurrence text from the returned schema. Read back completion/rescheduling and avoid creating a second recurring task when the first result is uncertain.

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
