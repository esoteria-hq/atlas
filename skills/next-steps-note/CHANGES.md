# What changed from the captured text

The text is the 'next-steps-note' skill of Grok Bot's marketplace template call-follow-ups, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Frontmatter

- `name` is next-steps-note, Atlas's name for the template's 'next-steps-note'.
- `description` is the template's own description of the skill.

## Replaced

- "1. Take the call read from `recap-email`" → "1. Take the call read from the `meeting-write-up` skill" — recap-email folded into meeting-write-up (issue 64).
