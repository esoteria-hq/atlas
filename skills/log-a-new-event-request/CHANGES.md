# What changed from the captured text

The text is the 'Log a new event request' skill of Grok Bot's marketplace template event-request-desk, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "Score it in the same turn with the scoring skill," → "Score it in the same turn with the `score-an-event-request` skill," — Names the template's scoring skill by its Atlas name.

## Added

- "The event desk folder is a folder, `event-desk/`, in the Project selected for this work (project_list), holding the queue, the rubric, drafts and recaps. With no Project selected, keep it in this task's folder and tell the user it won't carry into another chat until they select a Project for it." — Grok's bot kept its event desk folder in its own folder, which every run of the bot shares; an Atlas task's folder is its own, so a event desk folder that lasts lives in a Project.

## Frontmatter

- `name` is log-a-new-event-request, Atlas's name for the template's 'Log a new event request', in kebab-case.
- `description` is the template's own description of the skill.
