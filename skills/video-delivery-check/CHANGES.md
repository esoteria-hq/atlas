# What changed from the captured text

The text is the 'delivery-check' skill of Grok Bot's marketplace template video-editor, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "Loudness against the targets in cut-and-render." → "Loudness against the targets in the `video-cut-and-render` skill." — video-editor's cut-and-render is Atlas's video-cut-and-render.

## Can't-do lines added

None are left.

## Frontmatter

- `name` is video-delivery-check, Atlas's name for the template's 'delivery-check': delivery-check alone doesn't say it is video, so it takes its template's word video.
- `description` is the template's own description of the skill.

## Can't-do lines removed

- "looking at an image file" above "5. Freeze and black checks, especially at the end (ffmpeg freezedetect…": Atlas looks at a picture on the cloud computer with Read, and a frame pulled from a video with ffmpeg is such a picture (2026-11-03 verification, issue 72).
- "looking at an image file" above "8. Loudness against the targets in the `video-cut-and-render` skill.…": Atlas looks at a picture on the cloud computer with Read, and a frame pulled from a video with ffmpeg is such a picture (2026-11-03 verification, issue 72).
