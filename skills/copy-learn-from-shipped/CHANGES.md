# What changed from the captured text

The text is the 'learn-from-shipped' skill of Grok Bot's marketplace template product-marketer, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "3. Update /workspace/marketing/voice-profile.md:" → "3. Update `marketing/voice-profile.md` in the Project selected for this work (project_list) (with no Project selected, keep it in this task's folder and tell the user it won't carry into another chat until they select a Project for it):" — Grok's bot kept its marketing files in its own workspace folder, which every run of the bot shares; an Atlas task's folder is its own, so files that last live in a Project.
- "update /workspace/marketing/principles.md the same way, as a dated rev per the principles skill," → "update `marketing/principles.md` beside it the same way, as a dated rev per the `product-marketing-principles` skill," — Grok's bot kept its marketing files in its own workspace folder, which every run of the bot shares; an Atlas task's folder is its own, so files that last live in a Project.

## Frontmatter

- `name` is copy-learn-from-shipped, Atlas's name for the template's 'learn-from-shipped': the template's name with `copy-` in front, beside human-copywriter's learn-from-what-shipped; this one also revises the positioning principles.
- `description` is the template's own description of the skill.
