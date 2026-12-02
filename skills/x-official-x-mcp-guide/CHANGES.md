# What changed from the captured text

The text is X's plugin skill for Grok Bot, copied as captured with every captured file (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

- "X tools are included in Grok Bot at no cost: never estimate costs, check credits, or tell the user to buy credits." — In the description. False about Atlas: Atlas's X connector is X's official REST API, read with the app bearer token the user enters in Connectors, and draws on the user's prepaid X resource allowance (using-x-official).
- "The X plugin connects to X's hosted MCP server. The user taps **Connect** on the X card and signs in with X. Their developer account is created for them; they are not setting up an API app." — False about Atlas: Atlas's X connector is X's official REST API, read with the app bearer token the user enters in Connectors, and draws on the user's prepaid X resource allowance (using-x-official); there is no hosted MCP sign-in.
- "X tools are included in Grok Bot through the X connector, at no cost ([Billing](#billing))." — False about Atlas: Atlas's X connector is X's official REST API, read with the app bearer token the user enters in Connectors, and draws on the user's prepaid X resource allowance (using-x-official).
- "The X connector's OAuth is the only way in. Never ask for or accept a Bearer token, API key, password, or `X_BEARER_TOKEN`, and never call `api.x.com` yourself. The one secret you may request is the Chat PIN, by secret-request ([X Chat](#x-chat))." — False about Atlas: Atlas's X connector is X's official REST API, read with the app bearer token the user enters in Connectors, and draws on the user's prepaid X resource allowance (using-x-official), and the server calls api.x.com with it; credentials are still never asked for in chat (using-x-official).
- "This is the only X skill. Don't look for another one." — False about Atlas: using-x-official is Atlas's X guide, listed beside this one.
- "## Billing" — The heading of the section deleted next.
- "Every X tool is free. Don't estimate a cost, check credits, ask for cost confirmation, or mention buying credits, including for bulk reads and long pagination. Rate limits are per user ([429](#other-errors))." — False about Atlas: Atlas's X connector is X's official REST API, read with the app bearer token the user enters in Connectors, and draws on the user's prepaid X resource allowance (using-x-official).
- "### Built-in public reads" — The heading of the paragraph deleted next.
- "Public reads live on Grok Bot's built-in X tools, not on the user's X connection: post lookups (`get_posts_by_id`, `get_posts_by_ids`), search (`search_posts_all`, `get_posts_counts_recent`), user lookups (`get_users_by_username`, `get_users_by_usernames`, `get_users_by_id`, `search_users`), news (`search_news`, `get_news`), and trends (`get_trends_by_woeid`). For those, don't ask the user to connect X. Their absence from the user's X connection is expected: not error 2, not missing scopes, and not an outage. Likewise `get_users_me` exists only on the user's connection, so its absence next to built-in reads is not an error. The user's own account, home timeline, bookmarks, Spaces, communities, lists, chats, calls, and livestreams need their X connection." — False about Atlas: Atlas has no built-in X tools; its public reads are the X connector's X tools on the user's connection (using-x-official).
- "X tools don't use credits, so a credits error is unexpected. Don't send them to buy credits. Say:" — False about Atlas: Atlas's X connector is X's official REST API, read with the app bearer token the user enters in Connectors, and draws on the user's prepaid X resource allowance (using-x-official), so a credits error can be real.

## Renamed beyond single names

- "Grok Bot's built-in public X reads" became "Atlas's public X reads", in the description. Grok is Atlas (mapping table); Atlas's public reads are its X connector's tools, not built in.
- "then Grok Bot `box-secrets.json` (`card.CHAT_PIN`)" became "then the cloud computer's saved secrets (`card.CHAT_PIN`)". Grok's saved-secrets file is a file of secrets on its computer; Atlas's cloud computer holds no such secrets (the fixed list's "vendor tokens on the cloud computer"), and Atlas's Vault holds only website logins and contact details, so the step carries that can't-do line.
- "send a separate Yes/No question widget" became "ask a separate Yes/No question with SendToUser (type widget)". Grok's SendToUser question widget is SendToUser (type widget) (mapping table).
- "then `get_posts_by_id` (`get_posts_by_ids` for several)" became "then `ReadXPost` (`ReadXPost` for each of several)". X's MCP post lookups are Atlas's ReadXPost, one post a call (mapping table).

## Can't-do lines added

- Atlas can't do this step yet: X beyond public posts
- Atlas can't do this step yet: X beyond public posts
- Atlas can't do this step yet: X beyond public posts
- Atlas can't do this step yet: X beyond public posts
- Atlas can't do this step yet: X beyond public posts
- Atlas can't do this step yet: X beyond public posts
- Atlas can't do this step yet: X beyond public posts

## Frontmatter

- `name` is x-official-x-mcp-guide, Atlas's name for the plugin's x-mcp-guide: a plugin skill is named `<app>-<skill>` unless its name already starts with the app's.

## The Vault shipped

- When this skill was first imported, a step that kept a secret on the computer carried "Atlas can't do this step yet: the password vault". The Vault has shipped, but it holds only website logins and contact details, filled into web pages, so those steps carry the capability they really need instead: vendor tokens on the cloud computer, for the Chat PIN a helper reads there.

## Tool names in v2

- Tool names and tool families use the shared v2 mapping in `atlas/tool_names.py`, including SendToUser widgets and the merged Update tools. The capability and privacy corrections recorded above still apply.
