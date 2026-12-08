---
name: using-google
description: "When the user wants Google work beyond one quick read: editing a Doc, updating Sheets ranges or formulas, changing Slides, moving, organizing or sharing Drive files, or working through many Gmail threads or Calendar events, read this before your first Google step."
---

# Using Google

Load using-connected-apps for account selection, permission, pagination and outcome rules.
Atlas reaches Google through Direct Google APIs using Atlas-managed OAuth. The existing connection supplies authentication;
do not install another client or collect credentials to follow a source skill.

## Supported work

Use the email and calendar tools (SearchEmailThreads, ListCalendarEvents and the rest) and SearchConnectedFiles, ReadConnectedFile and UploadFile for their supported jobs. For additional methods use SearchGoogleMethods then RunGoogleMethod. Each discovered method has its own parameters and body schema. Product scopes differ; Google connection does not mean every Google API is available. Contacts, Tasks, Meet and Forms are there only on an account that granted them before; elsewhere SearchGoogleMethods leaves them out.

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
