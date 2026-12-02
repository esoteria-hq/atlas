# What changed from the captured text

The text is the 'Track what you owe after a yes' skill of Grok Bot's marketplace template event-request-desk, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "With Linear connected, offer one issue per deliverable in a project or team they name, with the due date and owner on it. Create them only after a yes." → "With Linear connected, offer one issue per deliverable in a project or team they name, with the due date and owner on it. Create them (CreateLinearIssue) only after a yes." — Names Atlas's Linear tool.
- "keep the list yourself and surface it in the Thursday check." → "keep the list yourself and surface it in the queue review (the `queue-review` skill, or a weekly routine the user set up by asking)." — The template's Thursday check routine doesn't come with the skill; the user sets up a routine by asking.

## Added

- "The event desk folder is a folder, `event-desk/`, in the Project selected for this work (project_list), holding the queue, the rubric, drafts and recaps. With no Project selected, keep it in this task's folder and tell the user it won't carry into another chat until they select a Project for it." — Grok's bot kept its event desk folder in its own folder, which every run of the bot shares; an Atlas task's folder is its own, so a event desk folder that lasts lives in a Project.

## Frontmatter

- `name` is track-what-you-owe-after-a-yes, Atlas's name for the template's 'Track what you owe after a yes', in kebab-case.
- `description` is the template's own description of the skill.
