# What changed from the captured text

The text is Glean's plugin skill for Grok Bot, copied as captured with every captured file (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

Nothing was deleted.

## Renamed beyond single names

- Glean's MCP tools `search`, `read_document` and `employee_search` became `RunAppAction` search, `RunAppAction` get_documents and `RunAppAction` find_people (without backticks where the captured name had none; `find_people(...)` and `get_documents "..."` inside a code span), the actions Atlas's Glean connector runs through RunAppAction (the using-glean skill; mapping table: the Glean MCP server and its tools). Glean's other MCP tools keep their names, with a can't-do line where a step needs them.
- "the Glean MCP server isn't connected for this host — point the user at their host's Glean MCP setup." became "Glean isn't connected — offer the Connect card (AskToConnect)." (mapping table: plugin connect card → the Connect card).

## Can't-do lines added

- Atlas can't do this step yet: Glean's own MCP tools and agents

## Frontmatter

- `name` is glean-stakeholders, Atlas's name for the plugin's stakeholders: a plugin skill is named `<app>-<skill>` unless its name already starts with the app's.
