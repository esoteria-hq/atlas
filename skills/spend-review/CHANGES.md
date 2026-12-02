# What changed from the captured text

The text is the 'Spend review' skill of Grok Bot's marketplace template apple-search-ads-review, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "Save the export and the dated review under the Apple Search Ads folder, then attach the review." → "Save the export and the dated review in an `apple-search-ads/` folder in the Project selected for this work (project_list). With no Project selected, keep it in this task's folder and tell the user it won't carry into another chat until they select a Project for it. Then attach the review to your reply (PublishFile, then the file on a MEDIA: line)." — Grok's bot kept its files in its own folder, which every run of the bot shares; an Atlas task's folder is its own, so files that last live in a Project. Atlas attaches a file to its reply with PublishFile.

## Frontmatter

- `name` is spend-review, Atlas's name for the template's 'Spend review', in kebab-case.
- `description` was rewritten: The template's routine doesn't come with the skill; the user sets up a routine by asking, and Skill finds a skill by its description.
