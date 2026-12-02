# What changed from the captured text

The text is the 'Sync to Notion, Linear, and Slack' skill of Grok Bot's marketplace template office-ops-desk, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "Always show a preview of exactly what you will write and get a yes before anything leaves the chat. One yes covers one push, not a standing permission." → "Always show a preview of exactly what you will write before you write it. Filing the Linear issues and mirroring into Notion that the user asked for goes ahead without another yes; a Slack post goes on DraftExternalMessage's review card, which shows the exact text, and posts only from there. Each push is its own request, not a standing permission." — A request authorizes the reversible issue and document edits it asks for, and a send goes on its review card (docs/adr/2026-10-15-requests-authorize-ordinary-work.md).
- "1. File one issue per facilities item," → "1. File one issue per facilities item (CreateLinearIssue)," — Names Atlas's Linear tool.
- "4. Update status and add comments on later runs." → "4. Update status and add comments on later runs (EditLinearIssue, CreateLinearComment)." — Names Atlas's Linear tools.
- "1. Post the digest as plain text in the channel they named, after they approved that exact text." → "1. Post the digest as plain text in the channel they named with DraftExternalMessage; its review card shows that exact text, and it posts only once they approve it." — Atlas posts to Slack through DraftExternalMessage's review card, not on a yes in the chat.

## Added

- "The office ops folder is `office-ops/` in the Project selected for this work (project_list), beside the ledger the `office-ops-ledger` skill builds. With no Project selected, keep it in this task's folder and tell the user it won't carry into another chat until they select a Project for it." — Grok's bot kept its office ops folder in its own folder, which every run of the bot shares; an Atlas task's folder is its own, so a office ops folder that lasts lives in a Project.

## Can't-do lines added

- Atlas can't do this step yet: Notion database rows and properties

## Frontmatter

- `name` is sync-to-notion-linear-and-slack, Atlas's name for the template's 'Sync to Notion, Linear, and Slack', in kebab-case.
- `description` is the template's own description of the skill.
