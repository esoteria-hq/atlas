# What changed from the captured text

The text is the 'brand-kit' skill of Grok Bot's marketplace template ebr-value-deck-builder, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "During `getting-started`, when the owner uploads" → "When the owner first asks for a deck in their brand, when the owner uploads" — The template's getting-started skill isn't imported (left out as a setup wizard).
- "Every deck this bot builds reads the Brand memory before generating." → "Every deck Atlas builds reads the Brand memory before generating, and starts from the owner's own template deck when there is one (the `slides` skill builds each slide on that deck's layouts, so its colours, fonts and logos carry over)." — Atlas is the one building; the slides skill starting from the owner's deck is the brand route it has.

## Can't-do lines added

- Atlas can't do this step yet: a brand palette without the brand's template deck

## Frontmatter

- `name` is deck-brand-kit, Atlas's name for the template's 'brand-kit': brand-kit with what it is a brand kit for, so it reads apart from other brand skills.
- `description` is the template's own description of the skill.
