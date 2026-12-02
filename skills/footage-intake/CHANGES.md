# What changed from the captured text

The text is the 'Footage intake' skill of Grok Bot's marketplace template best-video-editor, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "and hand the transcript to Captions and transcript." → "and hand the transcript to the `captions-and-transcript` skill." — best-video-editor's Captions and transcript is Atlas's captions-and-transcript.

## Added

- "An audio file sent in chat is transcribed for you: read it with ReadMessageFile, which gives each speaker's turns with their start times, not each word's. A video can't be sent in chat yet. One on the user's Mac reaches the cloud computer with CopyToCloudComputer (with the Mac's machineId), one in a connected drive, Slack or an email with DownloadFile (up to 100 MB), and a direct link to a public file downloads with the terminal, where ffmpeg and ffprobe run." — Grok's bot took a video upload on its own computer; Atlas's chat takes audio but not video yet, so the line names the routes that put a video on the cloud computer today.
- "The footage library is a folder, `footage-library/`, in the Project selected for this work (project_list), with one folder per source file and the cut log. With no Project selected, keep it in this task's folder and tell the user it won't carry into another chat until they select a Project for it." — Grok's bot kept its footage library in its own folder, which every run of the bot shares; an Atlas task's folder is its own, so a footage library that lasts lives in a Project.

## Can't-do lines added

- Atlas can't do this step yet: video ingest
- Atlas can't do this step yet: video ingest

## Frontmatter

- `name` is footage-intake, Atlas's name for the template's 'Footage intake', in kebab-case.
- `description` is the template's own description of the skill.

## Can't-do lines removed

- "looking at an image file" above "6. Reply with the specs in one line, the three most usable moments wit…": Atlas looks at a picture on the cloud computer with Read, and a frame pulled from a video with ffmpeg is such a picture (2026-11-03 verification, issue 72).
