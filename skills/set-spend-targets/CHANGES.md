# What changed from the captured text

The text is the 'Set spend targets' skill of Grok Bot's marketplace template apple-search-ads-review, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "Save under the Apple Search Ads folder as the targets sheet." → "Save it as the targets sheet in an `apple-search-ads/` folder in the Project selected for this work (project_list). With no Project selected, keep it in this task's folder and tell the user it won't carry into another chat until they select a Project for it." — Grok's bot kept its files in its own folder, which every run of the bot shares; an Atlas task's folder is its own, so files that last live in a Project.

## Frontmatter

- `name` is set-spend-targets, Atlas's name for the template's 'Set spend targets', in kebab-case.
- `description` was rewritten: The template's said only "cost per install target"; naming Apple Search Ads and ad spend lets Skill find it among the other ad skills.
