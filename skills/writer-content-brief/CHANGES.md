# What changed from the captured text

The text is the 'Writer content brief' skill of Grok Bot's marketplace template seo-aeo-desk, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "its row on the ideas board," → "its row on the ideas board (the `keyword-and-question-research` skill keeps it)," — Names the sibling skill that keeps the ideas board.
- "Save briefs under the search content folder." → "Save briefs in a `search-content/` folder in the Project selected for this work (project_list). With no Project selected, keep them in this task's folder and tell the user they won't carry into another chat until they select a Project for them." — Grok's bot kept its search content in its own folder, which every run of the bot shares; an Atlas task's folder is its own, so work that lasts lives in a Project.

## Frontmatter

- `name` is writer-content-brief, Atlas's name for the template's 'Writer content brief', in kebab-case.
- `description` was rewritten: The template's description with what the brief holds, so a search for an SEO or content brief finds it.
