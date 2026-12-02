# What changed from the captured text

The text is AgentMail's plugin skill for Grok Bot, copied as captured with every captured file (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

Nothing was deleted.

## Renamed beyond single names

- "Use AgentMail MCP tools to prepare and deliver email" became "Use AgentMail's operations through RunAppAction to prepare and deliver email". Atlas reaches AgentMail through its AgentMail connection, not an MCP server (mapping table: AgentMail MCP; the using-agentmail skill).
- "`reply_to_message`" became "`reply_message`", the AgentMail operation Atlas's connection replies with (mapping table: reply_to_message).
- "`agent-email-patterns`" became "`agentmail-agent-email-patterns`". A sibling skill of the plugin is named by its Atlas name, `<app>-<skill>` (spec: a link to another imported skill is rewritten to its Atlas name).

## Can't-do lines added

- Atlas can't do this step yet: AgentMail operations beyond one inbox's mail

## Frontmatter

- In `description`, "through the connected AgentMail MCP server" became "through the connected AgentMail connection" (mapping table: AgentMail MCP).
- `name` is agentmail-send-email, Atlas's name for the plugin's send-email: a plugin skill is named `<app>-<skill>` unless its name already starts with the app's.
