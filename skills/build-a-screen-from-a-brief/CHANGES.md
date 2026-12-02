# What changed from the captured text

The text is the 'Build a screen from a brief' skill of Grok Bot's marketplace template figma-bro, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "Read their library and list the components" → "Read their library (ListFigmaFileItems, kinds components and component_sets) and list the components" — Names Atlas's Figma read for a library.
- "Save under design handoff." → "Save it in `design-handoff/`. The design handoff folder is a folder, `design-handoff/`, in the Project selected for this work (project_list), holding the dated specs, audits and build sheets. With no Project selected, keep it in this task's folder and tell the user it won't carry into another chat until they select a Project for it." — figma bro kept its specs and audits in its own folder, which every run of the bot shares; an Atlas task's folder is its own, so files that last live in a Project.

## Added

- "Atlas reads, exports and comments on Figma files but doesn't draw in them, so the build sheet and an SVG mock (WriteFile, then PublishFile) are what you hand over." — Atlas reaches Figma through its REST API, which can't create frames.

## Can't-do lines added

- Atlas can't do this step yet: Figma's own MCP tools

## Frontmatter

- `name` is build-a-screen-from-a-brief, Atlas's name for the template's 'Build a screen from a brief', in kebab-case.
- `description` is the template's own description of the skill.
