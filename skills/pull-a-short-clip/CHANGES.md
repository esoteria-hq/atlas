# What changed from the captured text

The text is the 'Pull a short clip' skill of Grok Bot's marketplace template image-gen-bot, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "Hand the result to Export sizes, captions, and alt text." → "Hand the result to the `export-sizes-captions-and-alt-text` skill." — image-gen-bot's Export sizes, captions, and alt text is Atlas's export-sizes-captions-and-alt-text.

## Added

- "A video can't be sent in chat yet. One on the user's Mac reaches the cloud computer with CopyToCloudComputer (with the Mac's machineId), one in a connected drive, Slack or an email with DownloadFile (up to 100 MB), and a direct link to a public file downloads with the terminal, where ffmpeg and ffprobe run." — Grok's bot took a video upload on its own computer; Atlas's chat takes audio but not video yet, so the line names the routes that put a video on the cloud computer today.
- "The asset desk folder is a folder, `asset-desk/`, in the Project selected for this work (project_list), holding the look and size sheet and one folder per source recording. With no Project selected, keep it in this task's folder and tell the user it won't carry into another chat until they select a Project for it." — Grok's bot kept its asset desk folder in its own folder, which every run of the bot shares; an Atlas task's folder is its own, so a asset desk folder that lasts lives in a Project.

## Can't-do lines added

- Atlas can't do this step yet: video ingest

## Frontmatter

- `name` is pull-a-short-clip, Atlas's name for the template's 'Pull a short clip', in kebab-case.
- `description` is the template's own description of the skill.
