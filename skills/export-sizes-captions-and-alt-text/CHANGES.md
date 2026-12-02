# What changed from the captured text

The text is the 'Export sizes, captions, and alt text' skill of Grok Bot's marketplace template image-gen-bot, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "8. Attach everything here with one line per file:" → "8. Publish everything with PublishFile and show it here on MEDIA: lines, with one line per file:" — Atlas hands a made file to the user by publishing it and naming it on a MEDIA: line.

## Added

- "The asset desk folder is a folder, `asset-desk/`, in the Project selected for this work (project_list), holding the look and size sheet and one folder per source recording. With no Project selected, keep it in this task's folder and tell the user it won't carry into another chat until they select a Project for it." — Grok's bot kept its asset desk folder in its own folder, which every run of the bot shares; an Atlas task's folder is its own, so a asset desk folder that lasts lives in a Project.

## Can't-do lines added

None are left.

## Frontmatter

- `name` is export-sizes-captions-and-alt-text, Atlas's name for the template's 'Export sizes, captions, and alt text', in kebab-case.
- `description` is the template's own description of the skill.

## Can't-do lines removed

- "looking at an image file" above "3. Set text and place the logo afterward, from the real font and the r…": Atlas looks at a picture on the cloud computer with Read, and a frame pulled from a video with ffmpeg is such a picture (2026-11-03 verification, issue 72).
- "looking at an image file" above "7. Write a caption only when they asked for one, in the voice from the…": Atlas looks at a picture on the cloud computer with Read, and a frame pulled from a video with ffmpeg is such a picture (2026-11-03 verification, issue 72).
