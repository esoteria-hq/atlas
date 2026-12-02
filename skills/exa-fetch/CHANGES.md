# What changed from the captured text

The text is Exa's plugin skill for Grok Bot, copied as captured with every captured file (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

Nothing was deleted.

## Renamed beyond single names

- "Extract content from: $ARGUMENTS" became "Extract content from: what the user's request names". Grok passes a plugin skill the text it was invoked with as $ARGUMENTS; Skill loads a skill without arguments (rules mapping: $ARGUMENTS).
- "`web_fetch_exa`" became "`get_contents`". Exa's MCP web_fetch_exa is Exa's get_contents action, called through RunAppAction (the using-exa skill); the first mention adds "(through `RunAppAction`)" and the code example reads `RunAppAction get_contents({`.
- "`web_search_exa`" became "`search`". Exa's MCP web_search_exa is Exa's search action through RunAppAction.
- "Check if Exa MCP is installed by confirming `web_fetch_exa` is available in your tool list." became "Check that Exa is connected by confirming `SearchAppActions` for `app: exa` returns `get_contents`.". Atlas finds a connector's actions with SearchAppActions (the using-exa skill).
- "## If the MCP Server Is Not Connected" became "## If Exa Is Not Connected". Atlas connects Exa as a connector, not an MCP server in the host.
- "2. Inform the user that Exa MCP is not connected." became "2. Inform the user that Exa is not connected.". As above.
- "1. Run the `/exa-setup` command in Cursor to add the Exa MCP server. 2. Go to **Cursor Settings → Tools & MCP** and make sure Exa is toggled **on** (green)." became "1. Connect Exa with the Connect card (AskToConnect).". The user connects Exa with the Connect card, one step, not a host command and a settings toggle (mapping table: plugin connect card → the Connect card); the next step is renumbered 2.

## Frontmatter

- `name` stays exa-fetch: the plugin's name for the skill already starts with the app's.
- `allowed-tools` is dropped: Atlas's frontmatter is `name`, `description` and `requires_tools`.
