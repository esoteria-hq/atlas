# What changed from the captured text

The text is AgentMail's plugin skill for Grok Bot, copied as captured with every captured file (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

Nothing was deleted.

## Renamed beyond single names

- "- If no AgentMail MCP server is connected, use the SDK directly." became "- If AgentMail isn't connected (SearchAppActions app=agentmail), use the SDK directly.". Atlas reaches AgentMail through its AgentMail connection, not an MCP server (mapping table: AgentMail MCP; the using-agentmail skill).

## Can't-do lines added


## Frontmatter

- `name` stays agentmail: the plugin's name for the skill already starts with the app's.
