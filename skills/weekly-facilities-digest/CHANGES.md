# What changed from the captured text

The text is the 'Weekly facilities digest' skill of Grok Bot's marketplace template office-ops-desk, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "file the urgent and no-owner items through the sync skill." → "file the urgent and no-owner items through the `sync-to-notion-linear-and-slack` skill." — Names the template's sync skill by its Atlas name.

## Added

- "The office ops folder is `office-ops/` in the Project selected for this work (project_list), beside the ledger the `office-ops-ledger` skill builds. With no Project selected, keep it in this task's folder and tell the user it won't carry into another chat until they select a Project for it." — Grok's bot kept its office ops folder in its own folder, which every run of the bot shares; an Atlas task's folder is its own, so a office ops folder that lasts lives in a Project.

## Frontmatter

- `name` is weekly-facilities-digest, Atlas's name for the template's 'Weekly facilities digest', in kebab-case.
- `description` is the template's own description of the skill.
