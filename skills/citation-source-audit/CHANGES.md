# What changed from the captured text

The text is the 'Citation source audit' skill of Grok Bot's marketplace template ai-search-visibility, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "Offer to draft the top item through Draft the fix." → "Offer to draft the top item with the `draft-the-fix` skill." — Names the sibling skill by its Atlas name.
- "Save the audit dated under the visibility folder." → "Save the audit dated in a `visibility/` folder in the Project selected for this work (project_list). With no Project selected, keep it in this task's folder and tell the user it won't carry into another chat until they select a Project for it." — Grok's bot kept its visibility folder in its own folder, which every run of the bot shares; an Atlas task's folder is its own, so captures that last live in a Project.

## Frontmatter

- `name` is citation-source-audit, Atlas's name for the template's 'Citation source audit', in kebab-case.
- `description` was rewritten: The template's description didn't say whose answers; Skill finds a skill by its description.
