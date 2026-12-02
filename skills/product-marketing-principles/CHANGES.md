# What changed from the captured text

The text is the 'principles' skill of Grok Bot's marketplace template product-marketer, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "The voice profile at /workspace/marketing/voice-profile.md is its companion" → "The voice profile at `marketing/voice-profile.md`, beside it, is its companion" — Grok's bot kept its marketing files in its own workspace folder, which every run of the bot shares; an Atlas task's folder is its own, so files that last live in a Project.
- "Path /workspace/marketing/principles.md. A copy goes to Drive when it is connected, otherwise it lives in the workspace and is pasted into chat on request." → "Path `marketing/principles.md` in the Project selected for this work (project_list). With no Project selected, keep it in this task's folder and tell the user it won't carry into another chat until they select a Project for it. A copy goes to Drive when it is connected, otherwise it is pasted into chat on request." — Grok's bot kept its marketing files in its own workspace folder, which every run of the bot shares; an Atlas task's folder is its own, so files that last live in a Project.
- "The list is enforced by copy-review and by the anti-slop pass on every draft." → "The list is enforced by the `copy-review` skill and by the `humanizer` skill's pass on every draft." — product-marketer's anti-slop skill is merged into Atlas's humanizer, which holds the banned shapes.
- "and the anti-slop skill holds the full shape list." → "and the `humanizer` skill holds the full shape list." — product-marketer's anti-slop skill is merged into Atlas's humanizer, which holds the banned shapes.
- "copy the current file to /workspace/marketing/revs/principles-rev<N>-<date>.md." → "copy the current file to `marketing/revs/principles-rev<N>-<date>.md` beside it." — Grok's bot kept its marketing files in its own workspace folder, which every run of the bot shares; an Atlas task's folder is its own, so files that last live in a Project.

## Frontmatter

- `name` is product-marketing-principles, Atlas's name for the template's 'principles': a name that says what the principles are for; `principles` only made sense inside its bot.
- `description` is the template's own description of the skill.
