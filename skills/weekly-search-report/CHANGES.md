# What changed from the captured text

The text is the 'Weekly search report' skill of Grok Bot's marketplace template seo-aeo-desk, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "Search Console for their property when connected," → "Search Console for their property, read in the cloud computer's browser once the user signs in there (Take over, RequestTakeOver)," — Atlas has no Search Console connector; it reads a signed-in platform in the cloud computer's browser.
- "and delivered to the destination they picked as a draft first." → "and delivered to the destination they picked; a post or email goes out only on that send's card (DraftExternalMessage)." — Atlas attaches a file to the chat by publishing it, and anything that posts or emails goes out only on that send's review card, not as a draft the bot hands over.
- "no connection and no export means" → "no sign-in and no export means" — Atlas reads Search Console through a sign-in, not a connection.
- "Save reports under the search content folder." → "Save reports in a `search-content/` folder in the Project selected for this work (project_list). With no Project selected, keep them in this task's folder and tell the user they won't carry into another chat until they select a Project for them." — Grok's bot kept its search content in its own folder, which every run of the bot shares; an Atlas task's folder is its own, so work that lasts lives in a Project.

## Frontmatter

- `name` is weekly-search-report, Atlas's name for the template's 'Weekly search report', in kebab-case.
- `description` was rewritten: The template's weekly routine doesn't come with the skill; the rest names what the report reads.
