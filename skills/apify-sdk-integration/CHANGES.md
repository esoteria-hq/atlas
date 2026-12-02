# What changed from the captured text

The text is Apify's plugin skill for Grok Bot, copied as captured with every captured file (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

Nothing was deleted.

## Renamed beyond single names

- "Use the MCP tools if available: - `search-actors` — search the Apify Store by keyword - `fetch-actor-details` — get the Actor's input schema, output format, and pricing" became "Use Atlas's Apify tools through RunAppAction: - `search_actors` — search the Apify Store by keyword - `get_actor` and `get_default_build` — get the Actor's input schema, output format, and pricing". Apify's MCP tools search-actors and fetch-actor-details are Atlas's Apify operations search_actors, get_actor and get_default_build through RunAppAction (using-apify).
- "Use `fetch-actor-details` MCP tool or append" became "Use `get_actor` and `get_default_build` through RunAppAction or append". Apify's fetch-actor-details MCP tool is Atlas's get_actor and get_default_build through RunAppAction (using-apify).

## Can't-do lines added

- Atlas can't do this step yet: Apify's other tools

## Frontmatter

- `name` stays apify-sdk-integration: the plugin's name for the skill already starts with the app's.
