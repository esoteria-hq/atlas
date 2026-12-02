# What changed from the captured text

The text is FullEnrich's plugin skill for Grok Bot, copied as captured with every captured file (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

Nothing was deleted.

## Renamed beyond single names

- "ask the user to connect their CRM's MCP in the agent settings before continuing." became "ask the user to connect their CRM with the Connect card before continuing."; "ask the user to reconnect their CRM in their agent settings." became "ask the user to reconnect their CRM with the Connect card."; "Tell the user to reconnect their MCP in agent settings." became "Tell the user to reconnect it with the Connect card.". The user connects or reconnects an app in Atlas through the Connect card (AskToConnect), not in agent settings (mapping table: AuthenticateMcpServer, plugin connect card).

## Can't-do lines added

- Atlas can't do this step yet: connectors switched off in this build

## Frontmatter

- `name` is fullenrich-full-crm, Atlas's name for the plugin's full-crm: a plugin skill is named `<app>-<skill>` unless its name already starts with the app's.
