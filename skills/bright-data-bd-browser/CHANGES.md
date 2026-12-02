# What changed from the captured text

The text is Bright Data's plugin skill for Grok Bot, copied as captured with every captured file (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

- "2. Add `BROWSER_ZONE` to `mcp.json` env and ensure `PRO_MODE=true` or `GROUPS=browser`" — False about Atlas: there is no mcp.json; Atlas's Bright Data connection takes its zone and product in Connectors (using-bright-data).

## Renamed beyond single names

- "Automate browser interaction for: $ARGUMENTS" became "Automate browser interaction for what the user's request names.". Grok passes a plugin skill the text it was invoked with as $ARGUMENTS; Skill loads a skill without arguments, so the request names it (mapping table: $ARGUMENTS).
- "Use bd-scrape for static pages" became "Use bright-data-bd-scrape for static pages". The plugin's bd-scrape is Atlas's bright-data-bd-scrape (a sibling skill's Atlas name), in the description.
- "3. Run `/bd-setup` to verify the connection" became "3. Reconnect Bright Data in Connectors to verify the connection". Bright Data's /bd-setup command configures its MCP server in the plugin host; in Atlas the zone and product are set by reconnecting in Connectors (using-bright-data).

## Can't-do lines added

- Atlas can't do this step yet: Bright Data's other tools

## Frontmatter

- `name` is bright-data-bd-browser, Atlas's name for the plugin's bd-browser: a plugin skill is named `<app>-<skill>` unless its name already starts with the app's.
- `compatibility`, `allowed-tools`, `metadata` are dropped: Atlas's frontmatter is `name`, `description` and `requires_tools`.
