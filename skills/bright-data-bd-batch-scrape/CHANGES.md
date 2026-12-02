# What changed from the captured text

The text is Bright Data's plugin skill for Grok Bot, copied as captured with every captured file (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

Nothing was deleted.

## Renamed beyond single names

- "Process in parallel: $ARGUMENTS" became "Process in parallel what the user's request names.". Grok passes a plugin skill the text it was invoked with as $ARGUMENTS; Skill loads a skill without arguments, so the request names it (mapping table: $ARGUMENTS).
- "## If the MCP server is not connected" became "## If Bright Data is not connected". Atlas reaches Bright Data through its own connection (serp_search, read_public_page), not Bright Data's MCP server (using-bright-data).
- "1. The Bright Data MCP server is not connected" became "1. Bright Data is not connected in Atlas". The same: Atlas's Bright Data connection, not Bright Data's MCP server (mapping table: Bright Data MCP).
- "2. Run `/bd-setup` to configure and verify the connection" became "2. Reconnect Bright Data in Connectors to configure and verify the connection". Bright Data's /bd-setup command configures its MCP server in the plugin host; in Atlas the zone and product are set by reconnecting in Connectors (using-bright-data).

## Can't-do lines added

- Atlas can't do this step yet: Bright Data's other tools

## Frontmatter

- `name` is bright-data-bd-batch-scrape, Atlas's name for the plugin's bd-batch-scrape: a plugin skill is named `<app>-<skill>` unless its name already starts with the app's.
- `compatibility`, `allowed-tools`, `metadata` are dropped: Atlas's frontmatter is `name`, `description` and `requires_tools`.
