# What changed from the captured text

The text is the 'Google Sheets final check' skill of Grok Bot's marketplace template haggle-bot, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "1. `get_values` the visible header," → "1. Read back (RunGoogleMethod with the Sheets values get or batchGet method) the visible header," — get_values is the Google MCP bridge's tool; Atlas reads a sheet's values through RunGoogleMethod.

## Frontmatter

- `name` is google-sheets-final-check, Atlas's name for the template's 'Google Sheets final check', in kebab-case.
- `description` is the template's own description of the skill.
