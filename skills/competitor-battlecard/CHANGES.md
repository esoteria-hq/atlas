# What changed from the captured text

The text is the 'battlecard' skill of Grok Bot's marketplace template stalk-bot, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "Draft only: write to /workspace/dossiers/<competitor>/battlecard.md, summarize in chat, and if a writing or GTM messaging bot exists on the team, offer to send it over with SendToAgent." → "Draft only: write to `dossiers/<competitor>/battlecard.md`, summarize in chat, and attach it (PublishFile, then the file on a MEDIA: line)." — Atlas has no teammate bots to hand a draft to; the bot's folder becomes the Project's dossiers.

## Added

- "The dossiers are a folder, `dossiers/`, in the Project selected for this work (project_list): one folder per competitor, `_us/` for the user's own company. With no Project selected, keep them in this task's folder and tell the user they won't carry into another chat until they select a Project for it." — Grok's bot kept its dossiers in its own folder, which every run of the bot shares; an Atlas task's folder is its own, so dossiers that last live in a Project.

## Frontmatter

- `name` is competitor-battlecard, Atlas's name for the template's 'battlecard': a name that says what it does: a sales battlecard against one competitor.
- `description` was rewritten: the template's said a writing bot gets the draft, which Atlas has no teammate for, and named none of the battlecard's sections that Skill finds it by.
