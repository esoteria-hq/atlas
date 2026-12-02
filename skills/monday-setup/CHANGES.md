# What changed from the captured text

The text is monday.com's plugin skill for Grok Bot, copied as captured with every captured file (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

- "> If the OAuth prompt didn't appear, you can trigger it manually: > ``` > /mcp > ``` > Look for the `monday` server in the list and click "Connect"." — False about Atlas: Atlas has no /mcp command; the Connect card is how the user connects monday.
- " (the OAuth flow should have triggered automatically when the tool was called)" — False about Atlas: calling a tool doesn't start a sign-in; the Connect card does.
- "> 1. **Check `/mcp` list** — the `monday` server should appear. If missing, >    the plugin may not be enabled. Run: >    ``` >    claude plugin enable monday-crm >    ``` >    Then restart Claude Code or run `/reload-plugins`." — False about Atlas: Atlas has no plugins to enable or reload; a missing monday connection is fixed with the Connect card.
- "> 2. **OAuth didn't open a browser** — if you're in a headless or remote >    environment, OAuth may not redirect. Try running Claude Code on a >    machine with a browser, or configure the monday MCP manually: >    ``` >    claude mcp add --transport http monday https://mcp.monday.com/mcp >    ```" — False about Atlas: the Connect card opens the sign-in in the user's own browser, and the user can't add an MCP server from the chat.

## Renamed beyond single names

- "`mcp__monday__<tool>`" became "`<tool>`" (each time). The plugin host qualifies monday's MCP tool names; Atlas calls the connected monday server's tools by their own names with RunAppAction app=monday, as the rest of the text already names them (mapping table: mcp__; the using-monday skill).
- "`/monday-crm:<skill>`" became "`monday-<skill>`" (each time). Grok runs a plugin skill as a slash command; Atlas loads it by its Atlas name with Skill (mapping table: /<plugin>:<skill>).
- "AskUserQuestion" became "SendToUser (type widget)" (each time; mapping table: AskUserQuestion).
- "> This plugin connects Claude to your monday.com CRM boards" became "> The monday connector connects Atlas to your monday.com CRM boards" (mapping table: this plugin; the plugin host's agent is Atlas).
- "## Step 3: Prompt OAuth connection\n\nPrint:" became "## Step 3: Prompt OAuth connection\n\nOffer the Connect card (AskToConnect) and print:". The plugin host prompts for a bundled connector's OAuth itself; Atlas connects monday through the Connect card (mapping table: AuthenticateMcpServer, plugin connect card).
- "> The monday CRM plugin needs the monday MCP connector to work.\n> This plugin bundles the connector — Claude Code will prompt you to" became "> The monday CRM skills need the monday MCP connector to work.\n> Atlas's Connect card will prompt you to". The same.

## Frontmatter

- `name` is monday-setup, Atlas's name for the plugin's setup: a plugin skill is named `<app>-<skill>` unless its name already starts with the app's.
- `user-invocable`, `allowed-tools` are dropped: Atlas's frontmatter is `name`, `description` and `requires_tools`.
