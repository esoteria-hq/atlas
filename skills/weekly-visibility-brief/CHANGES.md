# What changed from the captured text

The text is the 'Weekly visibility brief' skill of Grok Bot's marketplace template ai-search-visibility, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "the spot check log," → "the log of any spot-check routine the user set up," — The template's routines don't come with the skill; a routine runs only when the user set one up by asking.
- "Pull it from the citation audit when you have one," → "Pull it from the `citation-source-audit` skill's audit when you have one," — Names the sibling skill by its Atlas name.
- "Fold in anything the spot check already reported" → "Fold in anything a spot-check routine already reported" — The template's routines don't come with the skill; a routine runs only when the user set one up by asking.
- "Save the brief dated under the visibility folder and attach it here, then deliver it to the destination the user picked. Anything that posts or emails goes to them as a draft first." → "Save the brief dated in a `visibility/` folder in the Project selected for this work (project_list). With no Project selected, keep it in this task's folder and tell the user it won't carry into another chat until they select a Project for it. Publish it to the chat (PublishFile), then deliver it to the destination the user picked. Anything that posts or emails goes out only on that send's card (DraftExternalMessage)." — Grok's bot kept its visibility folder in its own folder, which every run of the bot shares; an Atlas task's folder is its own, so captures that last live in a Project. Atlas attaches a file to the chat by publishing it, and anything that posts or emails goes out only on that send's review card, not as a draft the bot hands over.

## Frontmatter

- `name` is weekly-visibility-brief, Atlas's name for the template's 'Weekly visibility brief', in kebab-case.
- `description` was rewritten: The template's weekly routine doesn't come with the skill, and its description didn't say which visibility.
