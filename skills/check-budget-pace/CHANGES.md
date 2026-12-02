# What changed from the captured text

The text is the 'Check budget pace' skill of Grok Bot's marketplace template fuse, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "Save the pace read dated under ad spend watch." → "Save the pace read, dated, in an `ad-spend-watch/` folder in the Project selected for this work (project_list). With no Project selected, keep it in this task's folder and tell the user it won't carry into another chat until they select a Project for it." — Grok's bot kept its files in its own folder, which every run of the bot shares; an Atlas task's folder is its own, so files that last live in a Project.

## Frontmatter

- `name` is check-budget-pace, Atlas's name for the template's 'Check budget pace', in kebab-case.
- `description` was rewritten: The template's routine doesn't come with the skill; the user sets up a routine by asking, and Skill finds a skill by its description.
