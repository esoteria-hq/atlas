# What changed from the captured text

The text is the 'cut-and-render' skill of Grok Bot's marketplace template video-editor, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "the SETUP fact, and the video assets folder. Tools per video-tools." → "the user's video setup in memory, and the video assets folder. Tools per the `video-tools` skill." — The SETUP fact was saved by video-editor's getting-started skill, which Atlas doesn't take; the user's details live in memory.
- "8. Run delivery-check and fix every fail before delivering." → "8. Run the `video-delivery-check` skill and fix every fail before delivering." — video-editor's delivery-check is Atlas's video-delivery-check.
- "Deliver to the delivery spot in SETUP: a Google Drive preview link, their computer, or a download in this chat." → "Deliver to the delivery spot in their video setup: a Google Drive file (UploadFile), their Mac (CopyFromCloudComputer (with the Mac's machineId)), or a download in this chat (PublishFile, then a MEDIA: line)." — The SETUP fact is the user's video setup in memory; the three spots are reached through Atlas's own tools.

## Can't-do lines added

None are left.

## Frontmatter

- `name` is video-cut-and-render, Atlas's name for the template's 'cut-and-render': cut-and-render alone doesn't say it is video, so it takes its template's word video.
- `description` is the template's own description of the skill.

## Can't-do lines removed

- "looking at an image file" above "3. Camera audio can run 60 to 115 ms late against the lips (mic delay)…": Atlas looks at a picture on the cloud computer with Read, and a frame pulled from a video with ffmpeg is such a picture (2026-11-03 verification, issue 72).
- "looking at an image file" above "4. Captions come from a transcript of the cut and match what was said,…": Atlas looks at a picture on the cloud computer with Read, and a frame pulled from a video with ffmpeg is such a picture (2026-11-03 verification, issue 72).
