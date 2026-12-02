# What changed from the captured text

The text is the 'Captions and transcript' skill of Grok Bot's marketplace template best-video-editor, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Added

- "An audio file sent in chat is transcribed for you: read it with ReadMessageFile, which gives each speaker's turns with their start times, not each word's." — Atlas transcribes an audio file sent in chat, by speaker turn with start times; Grok transcribed on its own computer.
- "The footage library is a folder, `footage-library/`, in the Project selected for this work (project_list), with one folder per source file and the cut log. With no Project selected, keep it in this task's folder and tell the user it won't carry into another chat until they select a Project for it." — Grok's bot kept its footage library in its own folder, which every run of the bot shares; an Atlas task's folder is its own, so a footage library that lasts lives in a Project.

## Can't-do lines added

- Atlas can't do this step yet: video ingest

## Frontmatter

- `name` is captions-and-transcript, Atlas's name for the template's 'Captions and transcript', in kebab-case.
- `description` is the template's own description of the skill.

## Can't-do lines removed

- "looking at an image file" above "Captions that drift are worse than no captions.…": Atlas looks at a picture on the cloud computer with Read, and a frame pulled from a video with ffmpeg is such a picture (2026-11-03 verification, issue 72).
