# What changed from the captured text

The text is the 'Build the X watch list' skill of Grok Bot's marketplace template x-brief, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "When it is not, offer the connector once" → "When it is not, offer the X connector once (AskToConnect)" — Names Atlas's Connect card.
- "Save under x-brief." → "Save it as `x-brief/watch-list.md` in the Project selected for this work (project_list). With no Project selected, keep it in this task's folder and tell the user it won't carry into another chat until they select a Project for it." — Grok's bot kept its working files in its own folder, which every run of the bot shares; an Atlas task's folder is its own, so files that last live in a Project.

## Can't-do lines added

- Atlas can't do this step yet: X beyond public posts

## Frontmatter

- `name` is build-the-x-watch-list, Atlas's name for the template's 'Build the X watch list', in kebab-case.
- `description` was rewritten: The template's description never said X, which its bot didn't need to; Skill finds a skill by its description.
