# What changed from the captured text

The text is AgentMail's plugin skill for Grok Bot, copied as captured with every captured file (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

Nothing was deleted.

## Renamed beyond single names

- "Use AgentMail MCP inbox tools while preserving" became "Use AgentMail's inbox operations through RunAppAction while preserving". Atlas reaches AgentMail through its AgentMail connection, not an MCP server (mapping table: AgentMail MCP; the using-agentmail skill).
- "`agent-email-patterns`" became "`agentmail-agent-email-patterns`". A sibling skill of the plugin is named by its Atlas name, `<app>-<skill>` (spec: a link to another imported skill is rewritten to its Atlas name).

## Can't-do lines added

- Atlas can't do this step yet: AgentMail operations beyond one inbox's mail

## Frontmatter

- In `description`, "through the connected MCP server" became "through the connected AgentMail connection": Atlas reaches AgentMail through its AgentMail connection (SearchAppActions app=agentmail, RunAppAction), not an MCP server (the using-agentmail skill).
- `name` is agentmail-manage-inboxes, Atlas's name for the plugin's manage-inboxes: a plugin skill is named `<app>-<skill>` unless its name already starts with the app's.
