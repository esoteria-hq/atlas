# What changed from the captured text

The text is the 'Bids and budgets' skill of Grok Bot's marketplace template apple-search-ads-review, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "Save under the Apple Search Ads folder with the review date." → "Save the changes with the review date in an `apple-search-ads/` folder in the Project selected for this work (project_list). With no Project selected, keep it in this task's folder and tell the user it won't carry into another chat until they select a Project for it." — Grok's bot kept its files in its own folder, which every run of the bot shares; an Atlas task's folder is its own, so files that last live in a Project.

## Frontmatter

- `name` is bids-and-budgets, Atlas's name for the template's 'Bids and budgets', in kebab-case.
- `description` was rewritten: The template's didn't name Apple Search Ads, so a bid question for another platform would find it as readily.
