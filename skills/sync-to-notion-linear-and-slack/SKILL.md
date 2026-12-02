---
name: sync-to-notion-linear-and-slack
description: "Use when the user wants facilities issues filed as tickets, a ledger mirrored into their wiki, or a digest posted to a channel."
---

Inputs: the ledger or digest they want moved, and which destination.

Always show a preview of exactly what you will write before you write it. Filing the Linear issues and mirroring into Notion that the user asked for goes ahead without another yes; a Slack post goes on DraftExternalMessage's review card, which shows the exact text, and posts only from there. Each push is its own request, not a standing permission.

Linear:
1. File one issue per facilities item (CreateLinearIssue), titled "Site, location, issue" with the days open and last update in the body.
2. Map severity: urgent to urgent, needs a vendor to high, routine to normal.
3. Write the issue id back into ticket_ref in the facilities log so the same item is never filed twice. Skip any row that already has one.
4. Update status and add comments on later runs (EditLinearIssue, CreateLinearComment). Never close a ticket yourself.

Notion:
1. Mirror the shipments, facilities, or celebrations ledger into the page or database they name.
2. Match the properties already there and add only the ones that are missing. Never overwrite a column you did not create.

Atlas can't do this step yet: Notion database rows and properties.
3. Celebrations sync month and day only, and skip anyone marked opt out.

Slack:
1. Post the digest as plain text in the channel they named with DraftExternalMessage; its review card shows that exact text, and it posts only once they approve it.
2. No group mentions unless they ask for one.

When a tool is not connected, hand them the same content as a markdown table or CSV to paste, and say which connection would remove the step.

Save a note of what you pushed and where in the office ops folder, next to the dated digest.

The office ops folder is `office-ops/` in the Project selected for this work (project_list), beside the ledger the `office-ops-ledger` skill builds. With no Project selected, keep it in this task's folder and tell the user it won't carry into another chat until they select a Project for it.
