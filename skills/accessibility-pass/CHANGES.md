# What changed from the captured text

The text is the 'Accessibility pass' skill of Grok Bot's marketplace template critiquito, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "With a live URL you can check focus order and keyboard access directly," → "With a live URL you can check focus order and keyboard access directly in the browser (OpenUrl)," — Names the Atlas tool that opens a live page.
- "Save under design critiques with the screen name." → "Save it in `design-critiques/` with the screen name. The design critiques folder is a folder, `design-critiques/`, in the Project selected for this work (project_list), holding a dated critique for each screen reviewed and one open fix list per screen. With no Project selected, keep it in this task's folder and tell the user it won't carry into another chat until they select a Project for it." — Critiquito kept its critiques and fix lists in its own folder, which every run of the bot shares; an Atlas task's folder is its own, so files that last live in a Project.

## Frontmatter

- `name` is accessibility-pass, Atlas's name for the template's 'Accessibility pass', in kebab-case.
- `description` is the template's own description of the skill.
