# What changed from the captured text

The text is the 'Look and size sheet' skill of Grok Bot's marketplace template image-gen-bot, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Added

- "ListFigmaFileItems reads a Figma file's styles." — ListFigmaFileItems is how Atlas reads colors and fonts from Figma.
- "The asset desk folder is a folder, `asset-desk/`, in the Project selected for this work (project_list), holding the look and size sheet and one folder per source recording. With no Project selected, keep it in this task's folder and tell the user it won't carry into another chat until they select a Project for it." — Grok's bot kept its asset desk folder in its own folder, which every run of the bot shares; an Atlas task's folder is its own, so a asset desk folder that lasts lives in a Project.

## Frontmatter

- `name` is look-and-size-sheet, Atlas's name for the template's 'Look and size sheet', in kebab-case.
- `description` is the template's own description of the skill.
