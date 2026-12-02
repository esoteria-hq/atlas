# What changed from the captured text

The text is the 'Read an ad platform export' skill of Grok Bot's marketplace template fuse, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "Save under ad spend watch." → "Save the numbers ledger in an `ad-spend-watch/` folder in the Project selected for this work (project_list). With no Project selected, keep it in this task's folder and tell the user it won't carry into another chat until they select a Project for it." — Grok's bot kept its files in its own folder, which every run of the bot shares; an Atlas task's folder is its own, so files that last live in a Project.

## Frontmatter

- `name` is read-an-ad-platform-export, Atlas's name for the template's 'Read an ad platform export', in kebab-case.
- `description` was rewritten: "Ad numbers" for the template's "numbers", so a request about anything else pasted doesn't find it.
