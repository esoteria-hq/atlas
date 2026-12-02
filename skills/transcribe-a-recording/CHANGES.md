# What changed from the captured text

The text is the 'Transcribe a recording' skill of Grok Bot's marketplace template clip-bot, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "then hand the transcript to the moment finder." → "then hand the transcript to the `find-the-clippable-moments` skill." — The moment finder is clip-bot's skill, which Atlas takes as find-the-clippable-moments.

## Added

- "An audio file sent in chat is transcribed for you: read it with ReadMessageFile, which gives each speaker's turns with their start times, not each word's. ReadYouTubeTranscript reads a public YouTube video's captions with their timings. A video can't be sent in chat yet. One on the user's Mac reaches the cloud computer with CopyToCloudComputer (with the Mac's machineId), one in a connected drive, Slack or an email with DownloadFile (up to 100 MB), and a direct link to a public file downloads with the terminal, where ffmpeg and ffprobe run." — Grok's bot took a video upload on its own computer; Atlas's chat takes audio but not video yet, so the line names the routes that put a video on the cloud computer today. Audio sent in chat and public YouTube captions are the transcripts Atlas can read today.
- "The clip library is a folder, `clip-library/`, in the Project selected for this work (project_list), with one folder per recording inside it. With no Project selected, keep it in this task's folder and tell the user it won't carry into another chat until they select a Project for it." — Grok's bot kept its clip library in its own folder, which every run of the bot shares; an Atlas task's folder is its own, so a clip library that lasts lives in a Project.

## Can't-do lines added

- Atlas can't do this step yet: video ingest
- Atlas can't do this step yet: video ingest
- Atlas can't do this step yet: messages during a turn

## Frontmatter

- `name` is transcribe-a-recording, Atlas's name for the template's 'Transcribe a recording', in kebab-case.
- `description` is the template's own description of the skill.
