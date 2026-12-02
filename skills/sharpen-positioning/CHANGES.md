# What changed from the captured text

The text is the 'sharpen-positioning' skill of Grok Bot's marketplace template product-marketer, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "Use when the user brings competitive findings, when a teammate that researches competitors sends analysis, or when" → "Use when the user brings competitive findings, or when" — Grok's bot took findings from teammate bots; Atlas has none.
- "Competitive findings from the user (a paste, a doc, a link) or from a teammate that researches competitors." → "Competitive findings from the user (a paste, a doc, a link), or a brief from the `weekly-competitor-brief` skill." — Grok's bot took findings from teammate bots; Atlas researches competitors itself with weekly-competitor-brief.
- "then run the principles skill to write the rev." → "then run the `product-marketing-principles` skill to write the rev." — Atlas's name for the template's principles.
- "/workspace/marketing/positioning-read-<date>.md with" → "`marketing/positioning-read-<date>.md`, in the Project folder that holds the principles doc, with" — Grok's bot kept its marketing files in its own workspace folder, which every run of the bot shares; an Atlas task's folder is its own, so files that last live in a Project.

## Frontmatter

- `name` is sharpen-positioning, Atlas's name for the template's 'sharpen-positioning'.
- `description` was rewritten: the template's named findings from a teammate bot; Atlas has none.
