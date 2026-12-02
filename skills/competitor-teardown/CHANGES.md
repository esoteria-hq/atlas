# What changed from the captured text

The text is the 'teardown' skill of Grok Bot's marketplace template stalk-bot, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "(run walk-the-product first if missing)" → "(run the competitor-product-walk skill first if missing)" — The stalk-bot skill it names has an Atlas name that says what it does.
- "/workspace/dossiers/" → "dossiers/" — The bot's folder becomes the Project's `dossiers/` folder (the dossiers line above).

## Added

- "The dossiers are a folder, `dossiers/`, in the Project selected for this work (project_list): one folder per competitor, `_us/` for the user's own company. With no Project selected, keep them in this task's folder and tell the user they won't carry into another chat until they select a Project for it." — Grok's bot kept its dossiers in its own folder, which every run of the bot shares; an Atlas task's folder is its own, so dossiers that last live in a Project.

## Frontmatter

- `name` is competitor-teardown, Atlas's name for the template's 'teardown': a name that says what it does: a side-by-side onboarding teardown of a competitor and the user's product.
- `description` is the template's own description of the skill.
