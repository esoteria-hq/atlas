# What changed from the captured text

The text is Glean's plugin skill for Grok Bot, copied as captured with every captured file (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

Nothing was deleted.

## Renamed beyond single names

- The plugin's names for its other skills became their Atlas names, `<app>-<skill>` (skills/README.md, Grok plugin skills), in backticks and in "<skill> skill".
- "### Glean MCP Not Connected", "If you see errors about missing Glean MCP tools:" and "- See your host's Glean MCP setup documentation to configure a connection" became "### Glean Not Connected", "If you see errors about missing Glean tools:" and "- Offer the Connect card (AskToConnect) to connect Glean" (mapping table: the Glean MCP server; plugin connect card → the Connect card).

## Frontmatter

- `name` is glean-search, Atlas's name for the plugin's search: a plugin skill is named `<app>-<skill>` unless its name already starts with the app's.
