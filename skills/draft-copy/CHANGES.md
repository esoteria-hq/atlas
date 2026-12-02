# What changed from the captured text

The text is the 'draft-copy' skill of Grok Bot's marketplace template product-marketer, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "1. Read /workspace/marketing/principles.md at its current rev and /workspace/marketing/voice-profile.md. If the principles doc does not exist, write it first per the principles skill." → "1. Read `marketing/principles.md` at its current rev and `marketing/voice-profile.md` in the Project selected for this work (project_list). If the principles doc does not exist, write it first per the `product-marketing-principles` skill. With no Project selected, keep them in this task's folder and tell the user they won't carry into another chat until they select a Project for them." — Grok's bot kept its marketing files in its own workspace folder, which every run of the bot shares; an Atlas task's folder is its own, so files that last live in a Project.
- "contrast only on verified points per sharpen-positioning." → "contrast only on verified points per the `sharpen-positioning` skill." — Names the sibling skill as Atlas links skills.
- "- Run the anti-slop skill before the user sees anything." → "- Run the `humanizer` skill's pass before the user sees anything." — product-marketer's anti-slop skill is merged into Atlas's humanizer, which holds the banned shapes.
- "Never send outside this chat unless they explicitly ask." → "Never send outside this chat unless they explicitly ask, and then only through the send's review card." — Atlas sends only through the send's review card, which the user decides.
- "- After they ship or approve, run learn-from-shipped." → "- After they ship or approve, run the `copy-learn-from-shipped` skill." — Atlas's name for the template's learn-from-shipped.

## Frontmatter

- `name` is draft-copy, Atlas's name for the template's 'draft-copy'.
- `description` is the template's own description of the skill.
