# What changed from the captured text

The text is the 'Screenshot cleanup for docs' skill of Grok Bot's marketplace template image-gen-bot, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "then run Export sizes, captions, and alt text for any other size." → "then run the `export-sizes-captions-and-alt-text` skill for any other size." — image-gen-bot's Export sizes, captions, and alt text is Atlas's export-sizes-captions-and-alt-text.

## Added

- "A screenshot sent in chat is looked at with ReadMessageFile, with a question saying what to find; a still pulled on the cloud computer isn't." — Atlas looks at a picture the user sends in chat; it can't yet look at an image file on the cloud computer.
- "The asset desk folder is a folder, `asset-desk/`, in the Project selected for this work (project_list), holding the look and size sheet and one folder per source recording. With no Project selected, keep it in this task's folder and tell the user it won't carry into another chat until they select a Project for it." — Grok's bot kept its asset desk folder in its own folder, which every run of the bot shares; an Atlas task's folder is its own, so a asset desk folder that lasts lives in a Project.

## Can't-do lines added

None are left.

## Frontmatter

- `name` is screenshot-cleanup-for-docs, Atlas's name for the template's 'Screenshot cleanup for docs', in kebab-case.
- `description` is the template's own description of the skill.

## Can't-do lines removed

- "looking at an image file" above "2. Redact first: real names, email addresses, customer names, account …": Atlas looks at a picture on the cloud computer with Read, and a frame pulled from a video with ffmpeg is such a picture (2026-11-03 verification, issue 72).
- "looking at an image file" above "3. Crop to the thing the reader is meant to look at. Cut the interface…": Atlas looks at a picture on the cloud computer with Read, and a frame pulled from a video with ffmpeg is such a picture (2026-11-03 verification, issue 72).
