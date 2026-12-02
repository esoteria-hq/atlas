# What changed from the captured text

The text is the 'Run the spend and performance check' skill of Grok Bot's marketplace template fuse, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "Hand any urgent breach you cannot explain to the diagnosis skill in the same reply. When they say yes to a change, go to the fix list skill." → "Take any urgent breach you cannot explain to diagnose-what-broke in the same reply. When they say yes to a change, go to write-the-fix-list." — Atlas's names for the template's sibling skills, which Skill loads.
- "Save the check dated under ad spend watch." → "Save the check, dated, in an `ad-spend-watch/` folder in the Project selected for this work (project_list). With no Project selected, keep it in this task's folder and tell the user it won't carry into another chat until they select a Project for it." — Grok's bot kept its files in its own folder, which every run of the bot shares; an Atlas task's folder is its own, so files that last live in a Project.

## Frontmatter

- `name` is run-the-spend-and-performance-check, Atlas's name for the template's 'Run the spend and performance check', in kebab-case.
- `description` was rewritten: The template's routine doesn't come with the skill; the user sets up a routine by asking, and Skill finds a skill by its description.
