# What changed from the captured text

The text is the 'Clip captions and post copy' skill of Grok Bot's marketplace template clip-bot, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "in the user's voice when you have samples of it:" → "in the user's voice when you have samples of it (GetUserVoice):" — GetUserVoice is where Atlas reads the user's writing voice.

## Added

- "The clip library is a folder, `clip-library/`, in the Project selected for this work (project_list), with one folder per recording inside it. With no Project selected, keep it in this task's folder and tell the user it won't carry into another chat until they select a Project for it." — Grok's bot kept its clip library in its own folder, which every run of the bot shares; an Atlas task's folder is its own, so a clip library that lasts lives in a Project.

## Frontmatter

- `name` is clip-captions-and-post-copy, Atlas's name for the template's 'Clip captions and post copy', in kebab-case.
- `description` is the template's own description of the skill.
