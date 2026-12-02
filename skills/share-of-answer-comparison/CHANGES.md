# What changed from the captured text

The text is the 'Share of answer comparison' skill of Grok Bot's marketplace template ai-search-visibility, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "Save the scoreboard dated under the visibility folder and attach it." → "Save the scoreboard dated in a `visibility/` folder in the Project selected for this work (project_list). With no Project selected, keep it in this task's folder and tell the user it won't carry into another chat until they select a Project for it. Publish it to the chat (PublishFile)." — Grok's bot kept its visibility folder in its own folder, which every run of the bot shares; an Atlas task's folder is its own, so captures that last live in a Project. Atlas attaches a file to the chat by publishing it.

## Frontmatter

- `name` is share-of-answer-comparison, Atlas's name for the template's 'Share of answer comparison', in kebab-case.
- `description` was rewritten: The template's description with the words a user asks for a share-of-answer scoreboard in.
