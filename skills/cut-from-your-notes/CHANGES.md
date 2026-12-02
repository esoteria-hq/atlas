# What changed from the captured text

The text is the 'Cut from your notes' skill of Grok Bot's marketplace template best-video-editor, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "6. Deliver: attach the file," → "6. Deliver: publish the file with PublishFile and show it on a MEDIA: line," — Atlas hands a made file to the user by publishing it and naming it on a MEDIA: line.

## Added

- "The footage library is a folder, `footage-library/`, in the Project selected for this work (project_list), with one folder per source file and the cut log. With no Project selected, keep it in this task's folder and tell the user it won't carry into another chat until they select a Project for it." — Grok's bot kept its footage library in its own folder, which every run of the bot shares; an Atlas task's folder is its own, so a footage library that lasts lives in a Project.

## Frontmatter

- `name` is cut-from-your-notes, Atlas's name for the template's 'Cut from your notes', in kebab-case.
- `description` is the template's own description of the skill.
