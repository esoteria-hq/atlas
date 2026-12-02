# What changed from the captured text

The text is the 'Find the clippable moments' skill of Grok Bot's marketplace template clip-bot, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "No transcript means run the transcribe skill first." → "No transcript means run the `transcribe-a-recording` skill first." — clip-bot's transcribe skill is Atlas's transcribe-a-recording.

## Added

- "A transcript with only each speaker turn's start time gives approximate boundaries: say they are approximate." — The transcripts Atlas reads today carry each speaker turn's start time, not each word's, so a sentence boundary inside a turn is an estimate.
- "The clip library is a folder, `clip-library/`, in the Project selected for this work (project_list), with one folder per recording inside it. With no Project selected, keep it in this task's folder and tell the user it won't carry into another chat until they select a Project for it." — Grok's bot kept its clip library in its own folder, which every run of the bot shares; an Atlas task's folder is its own, so a clip library that lasts lives in a Project.

## Can't-do lines added

- Atlas can't do this step yet: video ingest

## Frontmatter

- `name` is find-the-clippable-moments, Atlas's name for the template's 'Find the clippable moments', in kebab-case.
- `description` is the template's own description of the skill.
