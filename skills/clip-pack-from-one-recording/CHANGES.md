# What changed from the captured text

The text is the 'Clip pack from one recording' skill of Grok Bot's marketplace template clip-bot, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "Transcribe first if there is no transcript, then run the moment finder end to end." → "Run the `transcribe-a-recording` skill first if there is no transcript, then the `find-the-clippable-moments` skill end to end." — clip-bot's transcribe skill and moment finder are Atlas's transcribe-a-recording and find-the-clippable-moments.
- "Cut every approved moment with the cut skill." → "Cut every approved moment with the `cut-a-clip` skill." — clip-bot's cut skill is Atlas's cut-a-clip.
- "Full post text is the caption skill." → "Full post text is the `clip-captions-and-post-copy` skill." — clip-bot's caption skill is Atlas's clip-captions-and-post-copy.

## Added

- "The clip library is a folder, `clip-library/`, in the Project selected for this work (project_list), with one folder per recording inside it. With no Project selected, keep it in this task's folder and tell the user it won't carry into another chat until they select a Project for it." — Grok's bot kept its clip library in its own folder, which every run of the bot shares; an Atlas task's folder is its own, so a clip library that lasts lives in a Project.

## Can't-do lines added

- Atlas can't do this step yet: messages during a turn

## Frontmatter

- `name` is clip-pack-from-one-recording, Atlas's name for the template's 'Clip pack from one recording', in kebab-case.
- `description` is the template's own description of the skill.
