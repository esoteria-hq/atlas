# What changed from the captured text

The text is the 'Share the shortlist' skill of Grok Bot's marketplace template sherlock, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "Slack, a short message to the channel they name," → "Slack, a short message to the channel they name (DraftExternalMessage, which puts it on its review card)," — Atlas posts to Slack through DraftExternalMessage's review card.

## Added

- "The search folder is a folder, `search/`, in the Project selected for this work (project_list), holding the scorecard, the shortlist and the pipeline list. With no Project selected, keep it in this task's folder and tell the user it won't carry into another chat until they select a Project for it." — Grok's bot kept its search folder in its own folder, which every run of the bot shares; an Atlas task's folder is its own, so a search folder that lasts lives in a Project.

## Frontmatter

- `name` is share-the-shortlist, Atlas's name for the template's 'Share the shortlist', in kebab-case.
- `description` is the template's own description of the skill.
