# What changed from the captured text

The text is the 'Lay out the case study' skill of Grok Bot's marketplace template customer-stories, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "When Figma is not connected, hand back the same blocks as a formatted doc" → "When Figma is not connected, or the page can't be built there, hand back the same blocks as a formatted doc (WriteDocument)" — Atlas reads Figma but can't build a page in it yet; WriteDocument makes the doc.

## Added

- "The proof bank is a folder, `proof-bank/`, in the Project selected for this work (project_list). With no Project selected, keep it in this task's folder and tell the user it won't carry into another chat until they select a Project for it." — Grok's bot kept the proof bank in its own folder, which every run of the bot shares; an Atlas task's folder is its own, so a proof bank that lasts lives in a Project.

## Can't-do lines added

- Atlas can't do this step yet: Figma's own MCP tools

## Frontmatter

- `name` is lay-out-the-case-study, Atlas's name for the template's 'Lay out the case study', in kebab-case.
- `description` is the template's own description of the skill.
