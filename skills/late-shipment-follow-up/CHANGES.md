# What changed from the captured text

The text is the 'Late shipment follow-up' skill of Grok Bot's marketplace template office-ops-desk, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "Never send it. When Gmail is connected, save it as a draft in their account and say it is sitting there unsent." → "Never send it on your own. When their mail is connected, save it as a draft in their account (SaveEmailDraft) and say it is sitting there unsent. When the user asks you to send it, DraftExternalMessage puts it on its review card and it goes only from there." — A send goes on Atlas's card for that send (.scratch/template-skills/spec.md, Approvals). SaveEmailDraft saves a draft in the user's Gmail or Outlook.

## Added

- "The office ops folder is `office-ops/` in the Project selected for this work (project_list), beside the ledger the `office-ops-ledger` skill builds. With no Project selected, keep it in this task's folder and tell the user it won't carry into another chat until they select a Project for it." — Grok's bot kept its office ops folder in its own folder, which every run of the bot shares; an Atlas task's folder is its own, so a office ops folder that lasts lives in a Project.

## Frontmatter

- `name` is late-shipment-follow-up, Atlas's name for the template's 'Late shipment follow-up', in kebab-case.
- `description` was rewritten: the template's ("Use when a shipment is past its ETA, ...") didn't say whose shipment, so a model asked about late office equipment loaded orders-and-returns, the user's own purchases, first (template ticket 13's live run).
