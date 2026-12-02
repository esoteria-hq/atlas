# What changed from the captured text

The text is Bright Data's plugin skill for Grok Bot, copied as captured with every captured file (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

Nothing was deleted.

## Renamed beyond single names

- "Extract content from: $ARGUMENTS" became "Extract content from what the user's request names.". Grok passes a plugin skill the text it was invoked with as $ARGUMENTS; Skill loads a skill without arguments, so the request names it (mapping table: $ARGUMENTS).
- "NOT for search engine queries (use bd-search) or interactive/login-gated pages (use bd-browser)." became "NOT for search engine queries (use bright-data-bd-search) or interactive/login-gated pages (use bright-data-bd-browser).". The plugin's bd-search and bd-browser are Atlas's bright-data-bd-search and bright-data-bd-browser (sibling skills' Atlas names), in the description.
- "scrape_as_markdown({ url: "<target url>" })" became "read_public_page({ url: "<target url>" })". Bright Data's scrape_as_markdown is Atlas's read_public_page through RunAppAction, a public page read through Web Unlocker (mapping table).
- "## If the MCP server is not connected" became "## If Bright Data is not connected". Atlas reaches Bright Data through its own connection (serp_search, read_public_page), not Bright Data's MCP server (using-bright-data).
- "1. The Bright Data MCP server is not connected" became "1. Bright Data is not connected in Atlas". The same: Atlas's Bright Data connection, not Bright Data's MCP server (mapping table: Bright Data MCP).
- "2. Run `/bd-setup` to configure and verify the connection" became "2. Reconnect Bright Data in Connectors to configure and verify the connection". Bright Data's /bd-setup command configures its MCP server in the plugin host; in Atlas the zone and product are set by reconnecting in Connectors (using-bright-data).

## Can't-do lines added

- Atlas can't do this step yet: Bright Data's other tools

## Frontmatter

- `name` is bright-data-bd-scrape, Atlas's name for the plugin's bd-scrape: a plugin skill is named `<app>-<skill>` unless its name already starts with the app's.
- `compatibility`, `allowed-tools`, `metadata` are dropped: Atlas's frontmatter is `name`, `description` and `requires_tools`.
