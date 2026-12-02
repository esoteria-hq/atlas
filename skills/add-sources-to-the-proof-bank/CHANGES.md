# What changed from the captured text

The text is the 'Add sources to the proof bank' skill of Grok Bot's marketplace template customer-stories, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "Fallbacks: an audio or video file you cannot read means you ask for the transcript text, or the export from their call recorder." → "Fallbacks: audio sent in chat is transcribed for you; read it with ReadMessageFile. A video file, or audio you cannot read, means you ask for the transcript text, or the export from their call recorder." — Atlas transcribes an audio file sent in chat; a video it can't take in yet.

## Added

- "The proof bank is a folder, `proof-bank/`, in the Project selected for this work (project_list). With no Project selected, keep it in this task's folder and tell the user it won't carry into another chat until they select a Project for it." — Grok's bot kept the proof bank in its own folder, which every run of the bot shares; an Atlas task's folder is its own, so a proof bank that lasts lives in a Project.

## Can't-do lines added

- Atlas can't do this step yet: video ingest

## Frontmatter

- `name` is add-sources-to-the-proof-bank, Atlas's name for the template's 'Add sources to the proof bank', in kebab-case.
- `description` is the template's own description of the skill.
