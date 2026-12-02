# What changed from the captured text

The text is the 'Learn from what shipped' skill of Grok Bot's marketplace template human-copywriter, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "Save under copy desk in the shipped log, and rewrite the voice profile in place." → "Log it in `copy-desk/shipped-log.md` and rewrite `copy-desk/voice-profile.md` in place, both in the Project selected for this work (project_list). With no Project selected, keep them in this task's folder and tell the user they won't carry into another chat until they select a Project for them." — Grok's bot kept its copy desk in its own folder, which every run of the bot shares; an Atlas task's folder is its own, so a copy desk that lasts lives in a Project.

## Frontmatter

- `name` is learn-from-what-shipped, Atlas's name for the template's 'Learn from what shipped', in kebab-case.
- `description` is the template's own description of the skill.
