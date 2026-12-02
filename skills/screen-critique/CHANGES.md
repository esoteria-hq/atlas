# What changed from the captured text

The text is the 'Screen critique' skill of Grok Bot's marketplace template critiquito, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "Save the critique and its open fix list under design critiques." → "Save the dated critique and the screen's open fix list in `design-critiques/`. The design critiques folder is a folder, `design-critiques/`, in the Project selected for this work (project_list), holding a dated critique for each screen reviewed and one open fix list per screen. With no Project selected, keep it in this task's folder and tell the user it won't carry into another chat until they select a Project for it." — Critiquito kept its critiques and fix lists in its own folder, which every run of the bot shares; an Atlas task's folder is its own, so files that last live in a Project.

## Added

- "How you see it: a screenshot or image the user sent, with ReadMessageFile and your question; a live URL, opened with OpenUrl and looked at with LookAtPage; a Figma frame link, read with ReadFigmaFile (its layers, sizes, text, fills and type) when Figma is connected. DownloadFigmaNode renders the frame as a PNG, but Atlas can't look at that file yet, so ask for a screenshot when the layers don't settle a visual question." — Names Atlas's route to each kind of screen the template accepts: a picture sent in chat is looked at with ReadMessageFile, a page with LookAtPage, a Figma frame read through Figma's REST API.

## Can't-do lines added

None are left.

## Frontmatter

- `name` is screen-critique, Atlas's name for the template's 'Screen critique', in kebab-case.
- `description` was rewritten: the template's ("Use when the user hands you one screen as a screenshot, an image, a Figma frame link, or a live URL and wants to know what to fix.") never said critique, design or UI; Skill finds a skill by its description, and the template's bot didn't need to.

## Can't-do lines removed

- "looking at an image file" above "Open with one line: who you think uses this screen and what they came …": Atlas looks at a picture on the cloud computer with Read, and a frame pulled from a video with ffmpeg is such a picture (2026-11-03 verification, issue 72).
