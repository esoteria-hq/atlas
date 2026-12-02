# What changed from the captured text

The text is the 'Cut a clip' skill of Grok Bot's marketplace template clip-bot, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "then attach it here with the timestamp range" → "then publish it with PublishFile and show it here on a MEDIA: line with the timestamp range" — Atlas hands a made file to the user by publishing it and naming it on a MEDIA: line.

## Added

- "The recording has to be on the cloud computer, where ffmpeg renders with the terminal; the `transcribe-a-recording` skill says how one gets there." — Grok's bot cut on its own computer; Atlas cuts on the cloud computer and says where the routes in are named.
- "The clip library is a folder, `clip-library/`, in the Project selected for this work (project_list), with one folder per recording inside it. With no Project selected, keep it in this task's folder and tell the user it won't carry into another chat until they select a Project for it." — Grok's bot kept its clip library in its own folder, which every run of the bot shares; an Atlas task's folder is its own, so a clip library that lasts lives in a Project.

## Can't-do lines added

- Atlas can't do this step yet: video ingest

## Frontmatter

- `name` is cut-a-clip, Atlas's name for the template's 'Cut a clip', in kebab-case.
- `description` is the template's own description of the skill.

## Can't-do lines removed

- "looking at an image file" above "4. Burn in captions word by word from the transcript, high contrast, i…": Atlas looks at a picture on the cloud computer with Read, and a frame pulled from a video with ffmpeg is such a picture (2026-11-03 verification, issue 72).
