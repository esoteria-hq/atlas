# What changed from the captured text

The text is the 'Interviewer coaching' skill of Grok Bot's marketplace template mr-toms, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "Anything they want a second look at goes in the coaching queue, and the weekly coaching review picks it up." → "Anything they want a second look at goes in a coaching queue file in the hiring folder, for a later review: one they ask for, or a weekly routine they set up by asking." — The template's weekly coaching review routine doesn't come with the skill; the user sets up a routine by asking.

## Added

- "The hiring folder is a folder, `hiring/`, in the Project selected for this work (project_list), holding the tracker and everything this skill saves. With no Project selected, keep it in this task's folder and tell the user it won't carry into another chat until they select a Project for it." — Grok's bot kept its hiring folder in its own folder, which every run of the bot shares; an Atlas task's folder is its own, so a hiring folder that lasts lives in a Project.

## Frontmatter

- `name` is interviewer-coaching, Atlas's name for the template's 'Interviewer coaching', in kebab-case.
- `description` is the template's own description of the skill.
