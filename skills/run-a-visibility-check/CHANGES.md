# What changed from the captured text

The text is the 'Run a visibility check' skill of Grok Bot's marketplace template ai-search-visibility, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "Take their pastes through Capture a pasted answer and fold" → "Take their pastes through the `capture-a-pasted-answer` skill and fold" — Names the sibling skill by its Atlas name.
- "Save today's capture under the visibility folder, then hand the results to the brief or the scoreboard." → "Save today's capture in a `visibility/` folder in the Project selected for this work (project_list). With no Project selected, keep it in this task's folder and tell the user it won't carry into another chat until they select a Project for it. Then hand the results to the `weekly-visibility-brief` skill or the `share-of-answer-comparison` skill." — Grok's bot kept its visibility folder in its own folder, which every run of the bot shares; an Atlas task's folder is its own, so captures that last live in a Project. The siblings are named by their Atlas names.

## Can't-do lines added

- Atlas can't do this step yet: messages during a turn

## Frontmatter

- `name` is run-a-visibility-check, Atlas's name for the template's 'Run a visibility check', in kebab-case.
- `description` was rewritten: The template's description named neither AI answers nor brand visibility in the words a user asks with; Skill finds a skill by its description.
