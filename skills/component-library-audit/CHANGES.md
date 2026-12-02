# What changed from the captured text

The text is the 'Component library audit' skill of Grok Bot's marketplace template figma-bro, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "Count instances of each when the file is connected." → "Count instances of each when the file is connected (ListFigmaFileItems for the components and component sets, ReadFigmaFile for the pages that use them)." — Names Atlas's Figma reads.
- "Write the fix list, and if they want you to make a change, get an explicit yes on each one. When Linear is connected, offer the fix tiers as issues they approve first." → "Write the fix list: Atlas reads Figma files but doesn't change them. When Linear is connected, offer the fix tiers as issues, filed with CreateLinearIssue once the user asks." — Atlas's Figma connection reads, exports and comments and can't edit a file; it files the issues the user asks for without another confirmation.
- "Save under design handoff." → "Save it in `design-handoff/`. The design handoff folder is a folder, `design-handoff/`, in the Project selected for this work (project_list), holding the dated specs, audits and build sheets. With no Project selected, keep it in this task's folder and tell the user it won't carry into another chat until they select a Project for it." — figma bro kept its specs and audits in its own folder, which every run of the bot shares; an Atlas task's folder is its own, so files that last live in a Project.

## Frontmatter

- `name` is component-library-audit, Atlas's name for the template's 'Component library audit', in kebab-case.
- `description` is the template's own description of the skill.
