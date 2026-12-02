# What changed from the captured text

The text is the 'Build the prompt list' skill of Grok Bot's marketplace template ai-search-visibility, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "Those are the only ones the spot check uses." → "Those are the only ones a spot-check routine the user sets up uses." — The template's routines don't come with the skill; a routine runs only when the user set one up by asking.
- "Save under the visibility folder." → "Save it in a `visibility/` folder in the Project selected for this work (project_list). With no Project selected, keep it in this task's folder and tell the user it won't carry into another chat until they select a Project for it." — Grok's bot kept its visibility folder in its own folder, which every run of the bot shares; an Atlas task's folder is its own, so captures that last live in a Project.

## Frontmatter

- `name` is build-the-prompt-list, Atlas's name for the template's 'Build the prompt list', in kebab-case.
- `description` was rewritten: The template's description didn't say the prompts are what AI assistants get asked, which its bot didn't need; Skill finds a skill by its description.
