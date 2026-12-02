# What changed from the captured text

The text is the 'Build the office ops ledger' skill of Grok Bot's marketplace template office-ops-desk, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "Save under the office ops folder as shipments.csv, facilities.csv, and celebrations.csv." → "Save them as shipments.csv, facilities.csv, and celebrations.csv in an `office-ops/` folder in the Project selected for this work (project_list). With no Project selected, keep them in this task's folder and tell the user they won't carry into another chat until they select a Project for them." — Grok's bot kept its ledger in its own folder, which every run of the bot shares; an Atlas task's folder is its own, so a ledger that lasts lives in a Project.

## Frontmatter

- `name` is office-ops-ledger, Atlas's name for the template's 'Build the office ops ledger': the template's name shortened to the thing it builds.
- `description` is the template's own description of the skill.
