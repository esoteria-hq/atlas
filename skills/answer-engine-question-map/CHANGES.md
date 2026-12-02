# What changed from the captured text

The text is the 'Answer engine question map' skill of Grok Bot's marketplace template seo-aeo-desk, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "and an offer to brief the top one." → "and an offer to brief the top one with the `writer-content-brief` skill." — Names the sibling skill by its Atlas name.
- "Save the question map under the search content folder." → "Save the question map in a `search-content/` folder in the Project selected for this work (project_list). With no Project selected, keep it in this task's folder and tell the user it won't carry into another chat until they select a Project for it." — Grok's bot kept its search content in its own folder, which every run of the bot shares; an Atlas task's folder is its own, so work that lasts lives in a Project.

## Frontmatter

- `name` is answer-engine-question-map, Atlas's name for the template's 'Answer engine question map', in kebab-case.
- `description` was rewritten: The template's description with the AEO term a user asks in.
