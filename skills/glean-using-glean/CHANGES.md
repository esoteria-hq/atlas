# What changed from the captured text

The text is Glean's plugin skill for Grok Bot, copied as captured with every captured file (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

- "The tools listed below come from the user's Glean MCP server connection. Refer to them by their bare names (`search`, `employee_search`, `meeting_lookup`, …) — the assistant resolves them against the active tool inventory." — False about Atlas: Atlas reaches Glean through its Glean connector's actions on RunAppAction, not through Glean MCP tools in its inventory.
- "In the raw MCP tool list, Glean tools appear as `mcp__glean_[server-name]__[tool]` where `[server-name]` is the user's configured server identifier (e.g., `default`, `production`, `acme`). The tool suffix after the final `__` is always consistent across deployments. Use whatever Glean server is visible in your tool inventory." — False about Atlas: it has no Glean MCP server and no mcp__glean_ tools.

## Renamed beyond single names

- Links between this package's files that were written relative to the linking file became the package-relative path Skill's file_path takes (mapping table: the package's own files).
- Glean's MCP tools `search`, `read_document` and `employee_search` became `RunAppAction` search, `RunAppAction` get_documents and `RunAppAction` find_people (without backticks where the captured name had none; `find_people(...)` and `get_documents "..."` inside a code span), the actions Atlas's Glean connector runs through RunAppAction (the using-glean skill; mapping table: the Glean MCP server and its tools). Glean's other MCP tools keep their names, with a can't-do line where a step needs them.
- "Use Glean MCP tools to answer" became "Use Atlas's Glean connector to answer" in the description (mapping table: the Glean MCP server → Atlas's Glean connector).
- "The Glean MCP server exposes a family of tools" became "Glean's own MCP server exposes a family of tools": the sentence describes Glean's server, which Atlas doesn't call; the can't-do lines mark the tools Atlas lacks (mapping table: the Glean MCP server).
- "If no Glean tools are visible, ask the user to set up Glean by prompting the harness (for example, `Set up Glean for me`)." became "If Glean isn't connected, offer the Connect card (AskToConnect)." (mapping table: plugin connect card → the Connect card).

## Can't-do lines added

- Atlas can't do this step yet: Glean's own MCP tools and agents
- Atlas can't do this step yet: Glean's own MCP tools and agents
- Atlas can't do this step yet: Glean's own MCP tools and agents (in reference/agents-as-tools.md)
- Atlas can't do this step yet: Glean's own MCP tools and agents (in reference/chat.md)
- Atlas can't do this step yet: Glean's own MCP tools and agents (in reference/code-search.md)
- Atlas can't do this step yet: Glean's own MCP tools and agents (in reference/gmail-search.md)
- Atlas can't do this step yet: Glean's own MCP tools and agents (in reference/knowledge-graph.md)
- Atlas can't do this step yet: Glean's own MCP tools and agents (in reference/meeting-lookup.md)
- Atlas can't do this step yet: Glean's own MCP tools and agents (in reference/memory.md)
- Atlas can't do this step yet: Glean's own MCP tools and agents (in reference/outlook-search.md)
- Atlas can't do this step yet: Glean's own MCP tools and agents (in reference/synthesis.md)
- Atlas can't do this step yet: Glean's own MCP tools and agents (in reference/user-activity.md)

## Frontmatter

- `name` is glean-using-glean, Atlas's name for the plugin's using-glean: a plugin skill is named `<app>-<skill>` unless its name already starts with the app's.
