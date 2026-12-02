# What changed from the captured text

The text is the 'Incumbent and competitor check' skill of Grok Bot's marketplace template account-book, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "Save the findings into the account file." → "Save the findings into the account file, `accounts/<company>.md` in the Project selected for this work (project_list). With no Project selected, keep it in this task's folder and tell the user it won't carry into another chat until they select a Project for it." — Grok's bot kept its account files in its own folder, which every run of the bot shares; an Atlas task's folder is its own, so a file that lasts lives in a Project.

## Frontmatter

- `name` is incumbent-and-competitor-check, Atlas's name for the template's 'Incumbent and competitor check', in kebab-case.
- `description` is the template's own description of the skill.
