# What changed from the captured text

The text is the 'Design token audit' skill of Grok Bot's marketplace template figma-bro, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "Save under design handoff." → "Save it in `design-handoff/`. The design handoff folder is a folder, `design-handoff/`, in the Project selected for this work (project_list), holding the dated specs, audits and build sheets. With no Project selected, keep it in this task's folder and tell the user it won't carry into another chat until they select a Project for it." — figma bro kept its specs and audits in its own folder, which every run of the bot shares; an Atlas task's folder is its own, so files that last live in a Project.

## Added

- "Atlas reads a file's styles (ListFigmaFileItems, kind styles) but not its variables, collections or modes; for those, ask for a token export." — Atlas reads Figma through its REST API, which names styles but not variables.

## Can't-do lines added

- Atlas can't do this step yet: Figma's own MCP tools

## Frontmatter

- `name` is design-token-audit, Atlas's name for the template's 'Design token audit', in kebab-case.
- `description` is the template's own description of the skill.
