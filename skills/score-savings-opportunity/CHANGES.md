# What changed from the captured text

The text is the 'score-savings-opportunity' skill of Grok Bot's marketplace template haggle-bot, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "For Switch, call research-alternatives first." → "For Switch, load the `research-alternatives` skill first." — Names the skill by its Atlas name.
- "7. Run the Google Sheets final check." → "7. Run the `google-sheets-final-check` skill." — Names the template's final-check skill by its Atlas name.

## Frontmatter

- `name` is score-savings-opportunity, Atlas's name for the template's 'score-savings-opportunity'.
- `description` is the template's own description of the skill.
