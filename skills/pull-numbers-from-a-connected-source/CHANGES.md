# What changed from the captured text

The text is the 'Pull numbers from a connected source' skill of Grok Bot's marketplace template fuse, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "Ask once for the project and query name, save both, and reuse them." → "Ask once for the project and query name, save both in the ad spend watch folder, and reuse them." — The bot saved them to its own memory; the folder in the Project holds them for every later run.
- "Hand every row to the export skill for column mapping and de-duplication," → "Hand every row to read-an-ad-platform-export for column mapping and de-duplication," — Atlas's name for the template's export skill, which Skill loads.
- "Save under ad spend watch." → "Save under an `ad-spend-watch/` folder in the Project selected for this work (project_list). With no Project selected, keep it in this task's folder and tell the user it won't carry into another chat until they select a Project for it." — Grok's bot kept its files in its own folder, which every run of the bot shares; an Atlas task's folder is its own, so files that last live in a Project.

## Added

- "Atlas reads a Google Sheet with RunGoogleMethod (the using-google skill), a Hex project with SearchAppActions and RunAppAction (the using-hosted-mcp-data skill), and a report email with SearchEmailThreads and ReadEmailThread." — The template named the sources but not how its tools reached them; these are Atlas's routes.

## Frontmatter

- `name` is pull-numbers-from-a-connected-source, Atlas's name for the template's 'Pull numbers from a connected source', in kebab-case.
- `description` was rewritten: The template's routine doesn't come with the skill; the user sets up a routine by asking, and Skill finds a skill by its description.
