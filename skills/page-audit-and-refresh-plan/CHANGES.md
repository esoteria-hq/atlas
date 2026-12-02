# What changed from the captured text

The text is the 'Page audit and refresh plan' skill of Grok Bot's marketplace template seo-aeo-desk, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "Save audits under the search content folder." → "Save audits in a `search-content/` folder in the Project selected for this work (project_list). With no Project selected, keep them in this task's folder and tell the user they won't carry into another chat until they select a Project for them." — Grok's bot kept its search content in its own folder, which every run of the bot shares; an Atlas task's folder is its own, so audits that last live in a Project.

## Frontmatter

- `name` is page-audit-and-refresh-plan, Atlas's name for the template's 'Page audit and refresh plan', in kebab-case.
- `description` is the template's own description of the skill.
