# What changed from the captured text

The text is the 'Build the lead ledger' skill of Grok Bot's marketplace template leadsworth, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "Save under the lead desk folder as leads.csv." → "Save it as `lead-desk/leads.csv` in the Project selected for this work (project_list). With no Project selected, keep it in this task's folder and tell the user it won't carry into another chat until they select a Project for it." — Grok's bot kept its files in its own folder, which every run of the bot shares; an Atlas task's folder is its own, so a file that lasts lives in a Project.

## Added

- "(merge-duplicate-leads)" — Atlas's name for leadsworth's "Merge duplicate leads".
- "(scored per lead-qualification)" — Atlas's name for leadsworth's "Score and qualify leads".

## Frontmatter

- `name` is build-the-lead-ledger, Atlas's name for the template's 'Build the lead ledger', in kebab-case.
- `description` is the template's own description of the skill.
