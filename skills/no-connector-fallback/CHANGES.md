# What changed from the captured text

The text is Grok Bot's, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

- "See "The box desktop" for how delegation and sign-in handoffs work." — Grok's box-desktop skill is not imported (spec); Atlas's own delegation rules (the Screen rule, delegating_prompt.py) say how browser steps and sign-in handoffs go to a computerUse Subagent.
- ", never for creating a pull request that a Cursor PR tool refused" — Atlas has no Cursor PR tool; its GitHub work goes through the GitHub connection.
- "- Exception: an email address for you, the agent, is not a missing-connector webmail signup. Use Grok Bot's native inboxes (ListEmailInboxes). Do not create an AgentMail or other third-party inbox in the browser." — Atlas has no native inboxes of its own, and AgentMail is one of Atlas's connectors (using-agentmail).
- "You can manage the user's plugins yourself." — Atlas can't install, uninstall or restart connectors itself; the user connects on the Connect card or the Connectors page.
- "A plugin is the install bundle, a marketplace bundle of connectors and skills, and a connector is the user-facing word for a service's MCP server." — Atlas has no plugin marketplace, plugin ids or setup fields; its connectors are the apps on the Connectors page, offered through the Connect card (AskToConnect).
- "Plugins are in the user's Cursor account (saved to Cursor settings and synced everywhere), and Grok Bot connects both the remote http/sse MCP servers they add and local ones that run on your computer." — Atlas has no Cursor account, and its custom MCP servers are hosted ones only (using-custom-mcp).
- "Uninstalling and restarting change the user's account, so when you drive them yourself with these tools, confirm with a question widget first; never remove a plugin without an explicit yes." — Atlas has no tools that uninstall or restart a connector.

## Renamed beyond single names

- "Your MCP discovery tool (GetMcpTools, or GetDynamicTools when tools come as namespaces) lists" became "Your discovery tool (GetDynamicTools) lists". One Atlas tool does both of Grok's discovery tools' jobs.
- "SearchPlugins also surfaces any usage guidance a connector advertises, so check it and follow that guidance." became "GetDynamicTools also surfaces any usage guidance a connector advertises, so check it and follow that guidance.". In Atlas a connector's usage guide comes with GetDynamicTools's results (usage_guide), not with the Connect card.
- "it arrives as a connector custom instruction" became "it arrives as the connector's using-<app> guide". Atlas carries a connector's guidance in its using-<app> guide (mapping table: CONNECTOR.md → the using-<app> guide).
- "Ask in one widget first only when" became "Ask with SendToUser (type widget) first only when". Grok's widget is Atlas's SendToUser (type widget).
- "Just dispatch a subagent to open the service (see "The box desktop" for which type), then follow that skill's typed-login path" became "Just dispatch a subagent to open the service, then follow the `sign-in` skill's typed-login path". "The box desktop" is Grok's box-desktop skill, which the spec leaves out; the typed-login path it pointed at is in `sign-in`.
- "check SearchPlugins first." became "check GetDynamicTools first.". Looking a connector up is GetDynamicTools's job in Atlas.

## Can't-do lines added


## Added

- "Read this first, before unblock-research, which is for when this leaves no way." — Added to the description: both skills loaded for one dead end, so it says which comes first (2026-11-03 verification, issue 64).
- Atlas frontmatter (`name`, `description`). The description is the captured catalog line with "a box CLI" renamed to "a CLI on the cloud computer".
- "For GitHub, the GitHub connection's tools come first, for writes above all; a `gh` login on the cloud computer is for reads and for GitHub work the user asked for directly, never a way around an action those tools refused (the `using-github` skill)." — Atlas reaches GitHub through its connection (ListGitHubRepositories, CloneGitHubRepository, PublishGitHubBranch, CheckGitHubWrite) first, and the step above signs `gh` in for reads, as using-github says; the first wording ("use the GitHub connection (GitHub tools) rather than gh") contradicted that step (2026-11-03 verification, issue 63).
- "When your instructions say this Atlas has no cloud computer yet, there is no browser or terminal of yours to reach for: say in one line what you can't reach, then offer what works now, such as connecting an app (AskToConnect), the user's own computer, or something they can send you." — The opening makes the cloud computer the default, and a profile without one had no word on what to do (2026-11-03 verification, issue 63).
- "A send through the browser goes to a computerUse Subagent, which proposes the site's send button with ProposeElementClick; its card waits in the chat." — A site's send button is held for ProposeElementClick (atlas/tools/cloud_computer_schemas.py). The audit's "and happens only on the user's click" is left out: approvals follow Grok Bot's (docs/adr/2026-10-29-approvals-follow-grok-bot-above-a-code-floor.md).

## Replaced

- "check GetDynamicTools, which also shows connectors waiting on sign-in or a grant, and run AskToConnect before reaching for the cloud computer." → "check GetDynamicTools, which also shows connections that need reconnecting, and search the apps Atlas can connect with AskToConnect (query), which shows no card, before reaching for the cloud computer." — GetDynamicTools shows connections needing reconnection, not grants; AskToConnect with a connector shows a card and ends the run, so the check is its search mode, which doesn't.
- "If a connector is connected or installable," → "If a connector is connected or available to connect," — Atlas installs nothing; the search says whether an app is available to connect.
- "Use the cloud computer only when GetDynamicTools has no row for the service and none is installable, or when the user asks you to use the browser or your desktop for it; otherwise a row reading needsGrant or needsAuth is a connector, so call AskToConnect and don't open the cloud computer for that service on your own." → "Use the cloud computer only when GetDynamicTools has no row for the service and the search finds none available to connect, or a working connection doesn't offer the operation you need, or when the user asks you to use the browser or the cloud computer's desktop for it; otherwise a connection reading needs_reconnect, or a match reading connected=no and available=yes, is a connector, so call AskToConnect with its id and don't open the cloud computer for that service on your own." — Atlas has no needsGrant or needsAuth; its connection state is needs_reconnect and its search says connected and available. Atlas also uses the browser when a working connection lacks the operation (its prompt's route order). Grok's "your desktop" is its box's desktop, which is the cloud computer's desktop in Atlas, not the user's own.
- "Install a missing connector with AskToConnect without asking" → "Ask for a missing connector with AskToConnect without asking" — Atlas installs nothing; the Connect card is how the user connects.
- "several plugins fit (Gmail or Outlook, Google or Outlook Calendar), or the plugin has no connector." → "several apps fit (Gmail or Outlook, Google or Outlook Calendar), or the app has no connector." — Atlas has no plugins.
- "To search for, install, or authenticate a connector," → "To search for, connect or reconnect a connector," — Atlas installs nothing; connecting and reconnecting are the Connect card.

## The Vault shipped

- When this skill was first imported, Atlas had no Vault: the sign-in step carried "Atlas can't do this step yet: the password vault", an added line sent the sign-in to Take over until it shipped, and the typed-login path was replaced by Take over. The Vault, the Secure Form and password managers have shipped (.scratch/cloud-computer-grok/issues/15-turn-on-imported-sign-in-skills.md), so the can't-do line and the added line are gone and the step follows the `sign-in` skill's order again, as Grok wrote it.

## Tool names in v2

- Tool names and tool families use the shared v2 mapping in `atlas/tool_names.py`, including SendToUser widgets and the merged Update tools. The capability and privacy corrections recorded above still apply.
