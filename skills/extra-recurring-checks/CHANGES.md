# What changed from the captured text

The text is the 'Extra recurring checks' skill of Grok Bot's marketplace template seo-aeo-desk, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "Three routines ship with you: the weekly ideas digest, the Monday search report, and the weekday topic watch. These are the others you can set up when someone asks for them. Build one only on an explicit yes, and use the timezone saved in memory." → "The template's own routines (a weekly ideas digest, a Monday search report, a weekday topic watch) don't come with this skill; any of them can be set up by asking too. These are the others worth offering. Set one up with the `writing-routines` skill only when the user asks for it, in the timezone saved in memory." — The template's routines don't come with the skill; a routine runs only when the user set one up by asking. Atlas writes a routine with the writing-routines skill.

## Frontmatter

- `name` is extra-recurring-checks, Atlas's name for the template's 'Extra recurring checks', in kebab-case.
- `description` was rewritten: The template's description counted on three routines its bot shipped with, which don't come with the skill.
