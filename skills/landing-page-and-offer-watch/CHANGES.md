# What changed from the captured text

The text is the 'landing-page-and-offer-watch' skill of Grok Bot's marketplace template market-researcher, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "in the working root." → "in the working root (market-capture-and-report)." — The working root is set in market-capture-and-report, now a separate skill.
- "one composed image per capture-and-report." → "one composed image per market-capture-and-report." — Atlas's name for the template's capture-and-report, which would otherwise read as a generic capture skill.
- "compose a before and after image per capture-and-report." → "compose a before and after image per market-capture-and-report." — Atlas's name for the template's capture-and-report, which would otherwise read as a generic capture skill.

## Frontmatter

- `name` is landing-page-and-offer-watch, Atlas's name for the template's 'landing-page-and-offer-watch'.
- `description` is the template's own description of the skill.
