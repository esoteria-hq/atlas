# What changed from the captured text

The text is Glean's plugin skill for Grok Bot, copied as captured with every captured file (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

Nothing was deleted.

## Renamed beyond single names

- The link placeholders `(URL)`, `(url)` and `([link])` in the output templates became `(<url>)`, the placeholder form the import check reads as a placeholder rather than a file.
- The plugin's names for its other skills became their Atlas names, `<app>-<skill>` (skills/README.md, Grok plugin skills), in backticks and in "<skill> skill".
- Glean's MCP tools `search`, `read_document` and `employee_search` became `RunAppAction` search, `RunAppAction` get_documents and `RunAppAction` find_people (without backticks where the captured name had none; `find_people(...)` and `get_documents "..."` inside a code span), the actions Atlas's Glean connector runs through RunAppAction (the using-glean skill; mapping table: the Glean MCP server and its tools). Glean's other MCP tools keep their names, with a can't-do line where a step needs them.
- "This skill drives the standard Glean MCP tools." became "This skill drives the standard Glean tools.": Atlas reaches Glean's search, documents and people through its Glean connector, and the can't-do lines mark the Glean MCP tools it lacks (mapping table: the Glean MCP server).
- "see the using-glean reference at `using-glean/reference/`" became "see the `glean-using-glean` skill's reference/ files": the plugin's using-glean is Atlas's glean-using-glean (skills/README.md, Grok plugin skills).

## Can't-do lines added

- Atlas can't do this step yet: Glean's own MCP tools and agents
- Atlas can't do this step yet: Glean's own MCP tools and agents

## Frontmatter

- `name` is glean-project-awareness, Atlas's name for the plugin's project-awareness: a plugin skill is named `<app>-<skill>` unless its name already starts with the app's.
