# What changed from the captured text

The text is the 'Rewrite a draft' skill of Grok Bot's marketplace template human-copywriter, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "(see Draft for a channel)" → "(see the `draft-for-a-channel` skill)" — Names Atlas's draft-for-a-channel, the template's Draft for a channel.
- "5. Run the anti-slop pass over" → "5. Run the `humanizer` skill's pass over" — Names Atlas's humanizer, which holds the template's Anti-slop pass since anti-slop-pass folded into it (issue 64).
- "switch to Edit a draft instead" → "switch to the `edit-a-draft` skill instead" — Names Atlas's edit-a-draft.
- "Save the source and the rewrite together, dated, under copy desk." → "Save the source and the rewrite together, dated, in a `copy-desk/` folder in the Project selected for this work (project_list). With no Project selected, keep them in this task's folder and tell the user they won't carry into another chat until they select a Project for them." — Grok's bot kept its copy desk in its own folder, which every run of the bot shares; an Atlas task's folder is its own, so a copy desk that lasts lives in a Project.

## Added

- "With no voice profile in the Project selected for this work (project_list), read how the user writes with GetUserVoice." — Grok's bot kept the voice profile in its own folder; Atlas learns how the user writes from their sent mail, which GetUserVoice reads.

## Frontmatter

- `name` is rewrite-a-draft, Atlas's name for the template's 'Rewrite a draft', in kebab-case.
- `description` is the template's own description of the skill.
