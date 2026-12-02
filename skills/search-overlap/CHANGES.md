# What changed from the captured text

The text is the 'search-overlap' skill of Grok Bot's marketplace template market-researcher, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "Save them as CORE TERMS in `_us/core-terms.md` and confirm the list with the user once, then never re-ask." → "Save them as CORE TERMS in `_us/core-terms.md` under the working root (market-capture-and-report) and confirm the list with the user once, then never re-ask." — The working root is set in market-capture-and-report, now a separate skill; the file lasts in the Project it names.

## Frontmatter

- `name` is search-overlap, Atlas's name for the template's 'search-overlap'.
- `description` is the template's own description of the skill.
