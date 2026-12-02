# What changed from the captured text

The text is the 'Compare versions' skill of Grok Bot's marketplace template critiquito, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "Update that screen's open fix list and save the comparison under design critiques." → "Update that screen's open fix list and save the comparison in `design-critiques/`. The design critiques folder is a folder, `design-critiques/`, in the Project selected for this work (project_list), holding a dated critique for each screen reviewed and one open fix list per screen. With no Project selected, keep it in this task's folder and tell the user it won't carry into another chat until they select a Project for it." — Critiquito kept its critiques and fix lists in its own folder, which every run of the bot shares; an Atlas task's folder is its own, so files that last live in a Project.

## Frontmatter

- `name` is compare-versions, Atlas's name for the template's 'Compare versions', in kebab-case.
- `description` is the template's own description of the skill.
