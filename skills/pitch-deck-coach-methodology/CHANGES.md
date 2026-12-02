# What changed from the captured text

The text is the 'pdc-methodology' skill of Grok Bot's marketplace template pitch-deck-coach, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

- "--- name: pdc-methodology description: >- Use with pitch-deck-coach for the v3.1 fundraising methodology: evidence, metric identity, today/next-proof/destination, and diagnosis. ---" — The skill's own frontmatter inside the captured text; the package's frontmatter replaces it.

## Replaced

- "The bot should therefore evaluate the deck" → "Atlas should therefore evaluate the deck" — Atlas is the coach; there is no bot.

## Frontmatter

- `name` is pitch-deck-coach-methodology, Atlas's name for the template's 'pdc-methodology': the template's pdc- prefix spelled out, so the name says which skill it goes with.
- `description` is the template's own description of the skill.
