# What changed from the captured text

The text is the 'Short clips from a long video' skill of Grok Bot's marketplace template best-video-editor, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "no transcript means you make one first," → "no transcript means you make one first with the `captions-and-transcript` skill," — best-video-editor's transcript comes from its Captions and transcript skill, Atlas's captions-and-transcript.

## Can't-do lines added

None are left.

## Frontmatter

- `name` is short-clips-from-a-long-video, Atlas's name for the template's 'Short clips from a long video', in kebab-case.
- `description` is the template's own description of the skill.

## Can't-do lines removed

- "looking at an image file" above "A moment that runs past the platform limit gets shown at both lengths …": Atlas looks at a picture on the cloud computer with Read, and a frame pulled from a video with ffmpeg is such a picture (2026-11-03 verification, issue 72).
