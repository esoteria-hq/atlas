# What changed from the captured text

The text is the 'Keyword and question research' skill of Grok Bot's marketplace template seo-aeo-desk, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "Save the ideas board under the search content folder." → "Save the ideas board in a `search-content/` folder in the Project selected for this work (project_list). With no Project selected, keep it in this task's folder and tell the user it won't carry into another chat until they select a Project for it." — Grok's bot kept its search content in its own folder, which every run of the bot shares; an Atlas task's folder is its own, so a board that lasts lives in a Project.

## Frontmatter

- `name` is keyword-and-question-research, Atlas's name for the template's 'Keyword and question research', in kebab-case.
- `description` is the template's own description of the skill.
