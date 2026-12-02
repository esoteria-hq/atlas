# What changed from the captured text

The text is the 'Build the voice profile' skill of Grok Bot's marketplace template human-copywriter, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "plus the standing slop list from the anti-slop pass." → "plus the standing slop list from the `humanizer` skill." — Names Atlas's humanizer, which holds the template's Anti-slop pass since anti-slop-pass folded into it (issue 64).
- "Save under copy desk as the voice profile." → "Save it as `copy-desk/voice-profile.md` in the Project selected for this work (project_list). With no Project selected, keep it in this task's folder and tell the user it won't carry into another chat until they select a Project for it." — Grok's bot kept its copy desk in its own folder, which every run of the bot shares; an Atlas task's folder is its own, so a copy desk that lasts lives in a Project.

## Added

- "With nothing handed over, GetUserVoice reads how the user writes from their sent mail." — Atlas reads the user's own sent mail with GetUserVoice, the best sample there is.

## Frontmatter

- `name` is build-the-voice-profile, Atlas's name for the template's 'Build the voice profile', in kebab-case.
- `description` was rewritten: the template's said memory held the profile; in Atlas it is a file in a Project. The added sentence says what the skill makes, so Skill finds it.
