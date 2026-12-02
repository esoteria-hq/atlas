# What changed from the captured text

The text is the 'learn-the-product' skill of Grok Bot's marketplace template product-marketer, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "Use on first run," → "Use the first time the user asks for product copy and no product facts are saved," — Grok's bot had a first run after its setup; Atlas has none, so the skill runs when no product facts exist yet.
- "7. Market language, when X is connected:" → "7. Market language, when X is connected (SearchX):" — Names Atlas's X search tool.
- "Path /workspace/marketing/voice-profile.md." → "Path `marketing/voice-profile.md` in the Project selected for this work (project_list). With no Project selected, keep it in this task's folder and tell the user it won't carry into another chat until they select a Project for it." — Grok's bot kept its marketing files in its own workspace folder, which every run of the bot shares; an Atlas task's folder is its own, so files that last live in a Project.
- "through the learn-from-shipped skill." → "through the `copy-learn-from-shipped` skill." — Atlas's name for the template's learn-from-shipped.
- "Write /workspace/marketing/product-facts.md (facts, claims, proof, each with source and date) and /workspace/marketing/voice-profile.md (the six sections above)." → "Write `marketing/product-facts.md` (facts, claims, proof, each with source and date) and `marketing/voice-profile.md` (the six sections above), both in that Project folder." — Grok's bot kept its marketing files in its own workspace folder, which every run of the bot shares; an Atlas task's folder is its own, so files that last live in a Project.

## Frontmatter

- `name` is learn-the-product, Atlas's name for the template's 'learn-the-product'.
- `description` is the template's own description of the skill.

## Description

- `description` rewritten in Grok Bot's built-in pattern (the moment, what it comes before, the neighbouring skill by name): it now says it is the first gathering and seller-context the kept facts, the developer's decision (2026-11-04, .scratch/verification-2026-11-03/phase-d/decisions.md; issue 64).
