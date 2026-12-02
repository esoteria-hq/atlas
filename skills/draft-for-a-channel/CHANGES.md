# What changed from the captured text

The text is the 'Draft for a channel' skill of Grok Bot's marketplace template human-copywriter, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "4. Run the anti-slop pass on it." → "4. Run the `humanizer` skill's pass on it." — Names Atlas's humanizer, which holds the template's Anti-slop pass (issue 64).
- "Save dated under copy desk." → "Save it, dated, in a `copy-desk/` folder in the Project selected for this work (project_list). With no Project selected, keep it in this task's folder and tell the user it won't carry into another chat until they select a Project for it." — Grok's bot kept its copy desk in its own folder, which every run of the bot shares; an Atlas task's folder is its own, so a copy desk that lasts lives in a Project.

## Added

- "With no voice profile in the Project selected for this work (project_list), read how the user writes with GetUserVoice." — Grok's bot kept the voice profile in its own folder; Atlas learns how the user writes from their sent mail, which GetUserVoice reads.

## Frontmatter

- `name` is draft-for-a-channel, Atlas's name for the template's 'Draft for a channel', in kebab-case.
- `description` was rewritten: the template's ("Use when the user hands you notes rather than a draft, ...") didn't say it writes, so a request to write copy from notes didn't find it among Skill's ten once the Product and Design skills joined; Skill finds a skill by its description.
