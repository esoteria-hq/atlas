# What changed from the captured text

The text is the 'Answer a spend question' skill of Grok Bot's marketplace template fuse, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "Inputs: the numbers ledger and the question." → "Inputs: the numbers ledger in the `ad-spend-watch/` folder of the Project selected for this work (project_list), and the question." — Grok's bot kept its files in its own folder, which every run of the bot shares; an Atlas task's folder is its own, so files that last live in a Project.

## Frontmatter

- `name` is answer-a-spend-question, Atlas's name for the template's 'Answer a spend question', in kebab-case.
- `description` was rewritten: "Ad spend numbers" for the template's "numbers", so an ad spend question finds it.
