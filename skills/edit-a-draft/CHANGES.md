# What changed from the captured text

The text is the 'Edit a draft' skill of Grok Bot's marketplace template human-copywriter, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "Then run the anti-slop pass." → "Then run the `humanizer` skill's pass." — Names Atlas's humanizer, which holds the template's Anti-slop pass (issue 64).
- "Save the original, the edit, and the change list together, dated, under copy desk." → "Save the original, the edit, and the change list together, dated, in a `copy-desk/` folder in the Project selected for this work (project_list). With no Project selected, keep them in this task's folder and tell the user they won't carry into another chat until they select a Project for them." — Grok's bot kept its copy desk in its own folder, which every run of the bot shares; an Atlas task's folder is its own, so a copy desk that lasts lives in a Project.

## Added

- "With no voice profile in the Project selected for this work (project_list), read how the user writes with GetUserVoice." — Grok's bot kept the voice profile in its own folder; Atlas learns how the user writes from their sent mail, which GetUserVoice reads.

## Frontmatter

- `name` is edit-a-draft, Atlas's name for the template's 'Edit a draft', in kebab-case.
- `description` was rewritten: The template's description with the kinds of writing and the words a user asks for a copy edit in, so a search for the copy-editing skill it replaces finds it.
