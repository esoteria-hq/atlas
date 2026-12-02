# What changed from the captured text

The text is Glean's plugin skill for Grok Bot, copied as captured with every captured file (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

Nothing was deleted.

## Renamed beyond single names

- Links between this package's files that were written relative to the linking file became the package-relative path Skill's file_path takes (mapping table: the package's own files).
- Each link to another of the plugin's skills, `[<text>](../<skill>/SKILL.md)` or a file in it, became "the `<Atlas name>` skill" or "<file> in the `<Atlas name>` skill", a section it pointed at kept as `#<anchor>` (spec, Copying rules: a link to another imported skill is rewritten to its Atlas name).
- The link placeholders `(URL)`, `(url)` and `([link])` in the output templates became `(<url>)`, the placeholder form the import check reads as a placeholder rather than a file.
- The plugin's names for its other skills became their Atlas names, `<app>-<skill>` (skills/README.md, Grok plugin skills), in backticks and in "<skill> skill".
- "Local tools (`Grep`, `Glob`, `Read`) see only the current repo" became "Local tools (`SearchFiles`, `Read`) see only the current repo". Grep and Glob are both SearchFiles (mapping table) and the host's Read stays Read, Atlas's tool of the same name, so the list names each Atlas tool once.
- Glean's MCP tools `search`, `read_document` and `employee_search` became `RunAppAction` search, `RunAppAction` get_documents and `RunAppAction` find_people (without backticks where the captured name had none; `find_people(...)` and `get_documents "..."` inside a code span), the actions Atlas's Glean connector runs through RunAppAction (the using-glean skill; mapping table: the Glean MCP server and its tools). Glean's other MCP tools keep their names, with a can't-do line where a step needs them.
- "(prefer local Grep/Glob)" became "(prefer local SearchFiles)" in the description: Grep and Glob are both SearchFiles (mapping table).

## Can't-do lines added

- Atlas can't do this step yet: Glean's own MCP tools and agents
- Atlas can't do this step yet: Glean's own MCP tools and agents
- Atlas can't do this step yet: Glean's own MCP tools and agents (in reference/exploration.md)
- Atlas can't do this step yet: Glean's own MCP tools and agents (in reference/plan-prep.md)

## Frontmatter

- `name` is glean-using-glean-code, Atlas's name for the plugin's using-glean-code: a plugin skill is named `<app>-<skill>` unless its name already starts with the app's.
