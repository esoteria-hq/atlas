# What changed from the captured text

The text is the 'Capture a pasted answer' skill of Grok Bot's marketplace template ai-search-visibility, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "Fallbacks: a screenshot works, read the text off it and say back what you read." → "Fallbacks: a screenshot sent in chat works, read the text off it with ReadMessageFile and say back what you read." — Atlas looks at a file the user sent in chat with ReadMessageFile.
- "Save under the visibility folder." → "Save it in a `visibility/` folder in the Project selected for this work (project_list). With no Project selected, keep it in this task's folder and tell the user it won't carry into another chat until they select a Project for it." — Grok's bot kept its visibility folder in its own folder, which every run of the bot shares; an Atlas task's folder is its own, so captures that last live in a Project.

## Frontmatter

- `name` is capture-a-pasted-answer, Atlas's name for the template's 'Capture a pasted answer', in kebab-case.
- `description` was rewritten: The template's description with the assistants named, so a search for a pasted ChatGPT answer finds it.
