# What changed from the captured text

The text is the 'Call scorecard' skill of Grok Bot's marketplace template sales-call-coach, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "Audio or video gets transcribed on your computer first." → "Audio sent in chat is transcribed for you; read it with ReadMessageFile." — Atlas transcribes an audio file sent in chat; Grok transcribed on its own computer.

## Added

- "The coaching log is a file, `coaching-log.md`, in the Project selected for this work (project_list). With no Project selected, keep it in this task's folder and tell the user it won't carry into another chat until they select a Project for it." — Grok's bot kept the coaching log in its own folder, which every run of the bot shares; an Atlas task's folder is its own, so a log that lasts lives in a Project.

## Can't-do lines added

- Atlas can't do this step yet: video ingest

## Renamed

- "rep" → "user", in 6 places — Atlas's word for the person it works for (AGENTS.md, Terminology).

## Frontmatter

- `name` is call-scorecard, Atlas's name for the template's 'Call scorecard', in kebab-case.
- `description` is the template's own description of the skill.
