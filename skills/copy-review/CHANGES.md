# What changed from the captured text

The text is the 'copy-review' skill of Grok Bot's marketplace template product-marketer, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "or copy this bot wrote against an older rev." → "or copy Atlas wrote against an older rev." — The bot is Atlas.
- "1. Re-read /workspace/marketing/principles.md, /workspace/marketing/voice-profile.md, and the banned-word list. Read the anti-slop skill for the banned shapes." → "1. Re-read `marketing/principles.md` and `marketing/voice-profile.md` in the Project selected for this work (project_list), and the banned-word list. Read the `humanizer` skill for the banned shapes." — Grok's bot kept its marketing files in its own workspace folder, which every run of the bot shares; an Atlas task's folder is its own, so files that last live in a Project. product-marketer's anti-slop skill is merged into Atlas's humanizer, which holds the banned shapes.
- "banned shapes from anti-slop," → "banned shapes from the humanizer," — product-marketer's anti-slop skill is merged into Atlas's humanizer, which holds the banned shapes.
- "6. Run the anti-slop skill over" → "6. Run the `humanizer` skill over" — product-marketer's anti-slop skill is merged into Atlas's humanizer, which holds the banned shapes.

## Frontmatter

- `name` is copy-review, Atlas's name for the template's 'copy-review'.
- `description` was rewritten: the template's said "this bot"; it is Atlas.
