# What changed from the captured text

The text is Exa's plugin skill for Grok Bot, copied as captured with every captured file (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

Nothing was deleted.

## Renamed beyond single names

- "| Web search | `web_search_exa` |" became "| Web search | `search` (through `RunAppAction`) |". Exa's MCP search tool web_search_exa is Exa's search action, which Atlas calls through RunAppAction (the using-exa skill; rules mapping: web_search_exa).
- "| Read a URL | `web_fetch_exa` |" became "| Read a URL | `get_contents` (through `RunAppAction`) |". Exa's MCP web_fetch_exa is Exa's get_contents action through RunAppAction (the using-exa skill; rules mapping: web_fetch_exa).
- "2. Add the MCP server in Cursor Settings → MCP" became "2. Connect Exa with the Connect card (AskToConnect)". Atlas connects Exa as a connector, not as an MCP server added in the host's settings (mapping table: plugin connect card → the Connect card).
- "3. Start searching with `/exa-search` or `/exa-fetch`" became "3. Start searching with the `exa-web-search` or `exa-fetch` skill". The plugin's slash commands are its skills, loaded with Skill by their Atlas names.
- "- **Tools not available**: Check if the Exa MCP server is installed. If `web_search_exa` or `web_fetch_exa` are not in your tool list, stop and request the user to: (1) run `/exa-setup` in Cursor to add the MCP server, and (2) go to **Cursor Settings → Tools & MCP** and make sure Exa is toggled **on** (green)." became "- **Tools not available**: Check if Exa is connected. If `SearchAppActions` for `app: exa` returns no `search` or `get_contents`, stop and request the user to connect Exa with the Connect card (AskToConnect).". Atlas finds Exa's actions with SearchAppActions and the user connects Exa with the Connect card, not by a host command and a settings toggle (mapping table: GetMcpTools → GetDynamicTools and the using-<app> guide; plugin connect card → the Connect card).

## Frontmatter

- `name` stays exa-best-practices: the plugin's name for the skill already starts with the app's.
