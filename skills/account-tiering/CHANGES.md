# What changed from the captured text

The text is the 'account-tiering' skill of Grok Bot's marketplace template signal-prospector, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "Weights live in memory as "Tiering weights"; the defaults are:" → "Weights live in Atlas's memory (memory) as "Tiering weights", saved when the owner changes them; the defaults are:" — Names Atlas's memory tool, where the user's own settings are kept.

## Frontmatter

- `name` is account-tiering, Atlas's name for the template's 'account-tiering'.
- `description` is the template's own description of the skill.
