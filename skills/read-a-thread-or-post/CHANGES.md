# What changed from the captured text

The text is the 'Read a thread or post' skill of Grok Bot's marketplace template x-brief, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "1. Open the link and read the whole thread," → "1. Open the link and read the whole thread (ReadXThread, or the public page)," — Names Atlas's X tool.
- "Save under x-brief when the user wants to keep it." → "Save it under `x-brief/` in the Project selected for this work (project_list) when the user wants to keep it." — Grok's bot kept its working files in its own folder, which every run of the bot shares; an Atlas task's folder is its own, so files that last live in a Project.

## Frontmatter

- `name` is read-a-thread-or-post, Atlas's name for the template's 'Read a thread or post', in kebab-case.
- `description` is the template's own description of the skill.
