# What changed from the captured text

The text is the 'Mine a batch of calls' skill of Grok Bot's marketplace template customer-stories, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Added

- "The proof bank is a folder, `proof-bank/`, in the Project selected for this work (project_list). With no Project selected, keep it in this task's folder and tell the user it won't carry into another chat until they select a Project for it." — Grok's bot kept the proof bank in its own folder, which every run of the bot shares; an Atlas task's folder is its own, so a proof bank that lasts lives in a Project.

## Can't-do lines added

- Atlas can't do this step yet: messages during a turn

## Frontmatter

- `name` is mine-a-batch-of-calls, Atlas's name for the template's 'Mine a batch of calls', in kebab-case.
- `description` is the template's own description of the skill.
