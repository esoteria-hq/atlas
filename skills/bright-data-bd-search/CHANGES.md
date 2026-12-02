# What changed from the captured text

The text is Bright Data's plugin skill for Grok Bot, copied as captured with every captured file (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

Nothing was deleted.

## Renamed beyond single names

- "Use bd-structured-data instead for platform-specific data" became "Use bright-data-bd-structured-data instead for platform-specific data". The plugin's bd-structured-data is Atlas's bright-data-bd-structured-data (a sibling skill's Atlas name), in the description.
- "Search the web for: $ARGUMENTS" became "Search the web for what the user's request names.". Grok passes a plugin skill the text it was invoked with as $ARGUMENTS; Skill loads a skill without arguments, so the request names it (mapping table: $ARGUMENTS).
- "Call the `search_engine` MCP tool: ``` search_engine({" became "Call `serp_search` through RunAppAction: ``` serp_search({". Bright Data's search_engine MCP tool is Atlas's serp_search, one Google query through the connection's SERP zone (using-bright-data).
- "If the `search_engine` tool is unavailable" became "If the `serp_search` tool is unavailable". Bright Data's search_engine is Atlas's serp_search (mapping table).
- "## If the MCP server is not connected" became "## If Bright Data is not connected". Atlas reaches Bright Data through its own connection (serp_search, read_public_page), not Bright Data's MCP server (using-bright-data).
- "1. The Bright Data MCP server is not connected" became "1. Bright Data is not connected in Atlas". The same: Atlas's Bright Data connection, not Bright Data's MCP server (mapping table: Bright Data MCP).
- "2. Run `/bd-setup` to configure and verify the connection" became "2. Reconnect Bright Data in Connectors to configure and verify the connection". Bright Data's /bd-setup command configures its MCP server in the plugin host; in Atlas the zone and product are set by reconnecting in Connectors (using-bright-data).

## Can't-do lines added

- Atlas can't do this step yet: Bright Data's other tools

## Frontmatter

- `name` is bright-data-bd-search, Atlas's name for the plugin's bd-search: a plugin skill is named `<app>-<skill>` unless its name already starts with the app's.
- `compatibility`, `allowed-tools`, `metadata` are dropped: Atlas's frontmatter is `name`, `description` and `requires_tools`.
