# What changed from the captured text

The text is Bright Data's plugin skill for Grok Bot, copied as captured with every captured file (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

- "2. Add `"PRO_MODE": "true"` to the `env` section in `mcp.json`, or set `"GROUPS": "ecommerce,social,business"` for selective access" — False about Atlas: there is no mcp.json; Atlas's Bright Data connection takes its zone and product in Connectors (using-bright-data).

## Renamed beyond single names

- "Always prefer this over bd-browser for supported platforms" became "Always prefer this over bright-data-bd-browser for supported platforms". The plugin's bd-browser is Atlas's bright-data-bd-browser (a sibling skill's Atlas name), in the description.
- "Retrieve structured data for: $ARGUMENTS" became "Retrieve structured data for what the user's request names.". Grok passes a plugin skill the text it was invoked with as $ARGUMENTS; Skill loads a skill without arguments, so the request names it (mapping table: $ARGUMENTS).
- "3. Run `/bd-setup` to verify the updated configuration" became "3. Reconnect Bright Data in Connectors to verify the updated configuration". Bright Data's /bd-setup command configures its MCP server in the plugin host; in Atlas the zone and product are set by reconnecting in Connectors (using-bright-data).

## Can't-do lines added

- Atlas can't do this step yet: Bright Data's other tools

## Frontmatter

- `name` is bright-data-bd-structured-data, Atlas's name for the plugin's bd-structured-data: a plugin skill is named `<app>-<skill>` unless its name already starts with the app's.
- `compatibility`, `allowed-tools`, `metadata` are dropped: Atlas's frontmatter is `name`, `description` and `requires_tools`.
