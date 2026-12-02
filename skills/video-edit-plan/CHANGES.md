# What changed from the captured text

The text is the 'edit-plan' skill of Grok Bot's marketplace template video-editor, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "Every raw take, the script if there is one, the SETUP fact, and the video assets index." → "Every raw take, the script if there is one, the user's video setup in memory (name, video type, footage source, delivery spot, font, highlight color, B-roll style, assets folder, hard no's; ask for what is missing, one question at a time), and the video assets index." — The SETUP fact was saved by video-editor's getting-started skill, which Atlas doesn't take; the user's details live in memory.
- "Footage and transcripts per video-tools." → "Footage and transcripts per the `video-tools` skill." — Names the skill as Atlas lists it.

## Frontmatter

- `name` is video-edit-plan, Atlas's name for the template's 'edit-plan': edit-plan alone doesn't say it is a video edit, so it takes its template's word video.
- `description` is the template's own description of the skill.
