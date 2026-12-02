# What changed from the captured text

The text is Airtable's plugin skill for Grok Bot, copied as captured with every captured file (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

Nothing was deleted.

## Frontmatter

- `name` stays airtable-overview: the plugin's name for the skill already starts with the app's.
- `license`, `metadata` are dropped: Atlas's frontmatter is `name`, `description` and `requires_tools`; the licence (`license: MIT`) is recorded in SOURCE.json.
