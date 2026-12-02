# What changed from the captured text

The text is the 'Platform versions and delivery check' skill of Grok Bot's marketplace template best-video-editor, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "Anything that posts, shares, or uploads to a channel goes to them as a draft or a link first." → "Anything that posts, shares, or uploads to a channel waits on its own card for the user to approve." — Atlas sends, shares and posts only on the action's card (docs/adr/2026-10-15-requests-authorize-ordinary-work.md).
- "A duration limit goes back to the cut skill," → "A duration limit goes back to the `cut-from-your-notes` skill," — best-video-editor's cut skill is Atlas's cut-from-your-notes.

## Added

- "The footage library is a folder, `footage-library/`, in the Project selected for this work (project_list), with one folder per source file and the cut log. With no Project selected, keep it in this task's folder and tell the user it won't carry into another chat until they select a Project for it." — Grok's bot kept its footage library in its own folder, which every run of the bot shares; an Atlas task's folder is its own, so a footage library that lasts lives in a Project.

## Can't-do lines added

None are left.

## Frontmatter

- `name` is platform-versions-and-delivery-check, Atlas's name for the template's 'Platform versions and delivery check', in kebab-case.
- `description` is the template's own description of the skill.

## Can't-do lines removed

- "looking at an image file" above "6. Deliver where they asked. Anything that posts, shares, or uploads t…": Atlas looks at a picture on the cloud computer with Read, and a frame pulled from a video with ffmpeg is such a picture (2026-11-03 verification, issue 72).
