# What changed from the captured text

The text is the 'UI copy pass' skill of Grok Bot's marketplace template critiquito, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "Save the rewrite under design critiques with the screen name." → "Save the rewrite in `design-critiques/` with the screen name. The design critiques folder is a folder, `design-critiques/`, in the Project selected for this work (project_list), holding a dated critique for each screen reviewed and one open fix list per screen. With no Project selected, keep it in this task's folder and tell the user it won't carry into another chat until they select a Project for it." — Critiquito kept its critiques and fix lists in its own folder, which every run of the bot shares; an Atlas task's folder is its own, so files that last live in a Project.

## Frontmatter

- `name` is ui-copy-pass, Atlas's name for the template's 'UI copy pass', in kebab-case.
- `description` is the template's own description of the skill.
