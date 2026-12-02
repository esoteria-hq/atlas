# What changed from the captured text

The text is the 'messaging-matrix' skill of Grok Bot's marketplace template market-researcher, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "Keep the previous version at `_us/matrix/<date>-matrix.md` so the drift" → "Keep the previous version at `_us/matrix/<date>-matrix.md` under the working root (market-capture-and-report) so the drift" — The working root is set in market-capture-and-report, now a separate skill; the matrix history lasts in the Project it names.

## Frontmatter

- `name` is messaging-matrix, Atlas's name for the template's 'messaging-matrix'.
- `description` is the template's own description of the skill.
