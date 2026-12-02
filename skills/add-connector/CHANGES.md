# What changed from the captured text

The text is Grok Bot's, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

- "A connector ships inside a plugin (a marketplace bundle of connectors and skills, or one of Cursor's curated connectors) and lives in the user's Cursor account; you manage them with SearchPlugins, GetPlugin, InstallPlugin, AddMcpServer, GetMcpServerStatus, and AuthenticateMcpServer." — Atlas has no plugin marketplace, plugin ids or setup fields; its connectors are the apps on the Connectors page, offered through the Connect card (AskToConnect).
- "It is read-only, so it needs no confirmation." — AskToConnect shows the user a card and ends the run; it is not a read-only search.
- "Every result carries a STABLE plugin id, an install state, and what it includes; branch on that:" — Atlas has no plugin marketplace, plugin ids or setup fields; its connectors are the apps on the Connectors page, offered through the Connect card (AskToConnect).
- "GetPlugin lists the plugin's MCP servers with their ids and statuses, and" — Atlas has no plugin detail call.
- "A plugin the user's team provides also reads `installed=yes` (`team-default` / `team-required`) — it is already theirs, so there is nothing to install." — Atlas is one agent for one user; there are no other agents, teams or shared bots.
- "- Call GetPlugin with the plugin id first. SearchPlugins does not resolve setup fields, so this is the only place the required fields, which of them are secret, and the full set of connectors and skills the plugin adds show up — read it before you install." — Atlas has no plugin marketplace, plugin ids or setup fields; its connectors are the apps on the Connectors page, offered through the Connect card (AskToConnect).
- "- Pass any setup fields GetPlugin lists in InstallPlugin's `values` argument, keyed by the field key it shows. Ask the user for any secret you don't already have rather than guessing, and never invent a value. (Don't use a secret-request for these — that surface writes messaging-channel credentials, not plugin setup values.)" — Atlas has no plugin marketplace, plugin ids or setup fields; its connectors are the apps on the Connectors page, offered through the Connect card (AskToConnect). Atlas never collects a connector's secret in chat.
- "InstallPlugin and AddMcpServer emit it themselves for any connector that lands needsAuth, and AuthenticateMcpServer emits it when you start auth directly." — Atlas shows the card one way only: AskToConnect.
- "; if the tool's schema also takes an `account_label`, pass the label the status listing shows (`default` for a single unlabeled account)" — AskToConnect takes no account_label.
- "It runs on your computer, and the same command also runs in this user's other agents, so say that when you confirm." — Atlas is one agent for one user; there are no other agents, teams or shared bots.

## Renamed beyond single names

- "send a question widget listing only the real matches" became "ask with SendToUser (type widget), listing only the real matches". A question widget is Grok's SendToUser (type widget); "send a SendToUser (type widget)" would not read.
- "Ask in one widget first only when" became "Ask with SendToUser (type widget) first only when". Grok's widget is Atlas's SendToUser (type widget).
- "Call InstallPlugin with the plugin id from SearchPlugins, never a display name." became "Call AskToConnect with the provider id, never a display name.". AskToConnect names a connector by its provider id (hubspot, salesforce, google, slack); Atlas has no plugin id.
- "confirm with a question widget, then call AddMcpServer" became "confirm with SendToUser (type widget), then call AddMcpServer". Grok's question widget is Atlas's SendToUser (type widget).

## Can't-do lines added

- Atlas can't do this step yet: adding a connector from chat
- Atlas can't do this step yet: adding a connector from chat

## Added

- Atlas frontmatter (`name`, `description`). The description is the captured catalog line, renamed by the table.
- "The catalog is the apps Atlas can connect. A search shows no card and your run carries on; each match gives its id, whether it is connected, and whether it is available in this build." — What AskToConnect's search mode returns (atlas/tools/connectable_apps.py), so the branches below read its answer.
- "**`available=no`**: Atlas knows the service, but it can't be connected in this build (the match's reason says so). Tell the user this plainly, and name the closest available match as a substitute. A match with connects_on connects from its tile on the Connectors page, not a Connect card, so point the user there." — The search reports an app switched off in this build as not available rather than hiding it, and a hosted MCP app connects from its Connectors tile (atlas/tools/connectable_apps.py).
- "Before calling it, write the answer and preparation you can give without the app: the call ends the run and you call no tool after it." — AskToConnect with a connector ends the run (atlas/tools/ask_to_connect.py).
- "A Connect card works only in a chat. In a routine, a wake-up or a check, report it stuck with PublishResultCard (stuck_fix connect and the connector)." — AskToConnect refuses a Connect card outside a chat and says to report it stuck (atlas/tools/ask_to_connect.py).
- "The user can add a hosted MCP server (an https URL) themselves under Custom MCP on the Connectors page; give them the endpoint URL from the service's docs. A local npx or uvx command can't be added." — Atlas can't add a server from chat, but the user can add a hosted one on the Connectors page (the `using-custom-mcp` skill: hosted Streamable HTTP only).

## Replaced

- "search the catalog, install, and authenticate." → "search the catalog, then connect it on its Connect card." — Atlas installs nothing: AskToConnect's search mode is the catalog search (query), and its Connect card (connector) is how the user connects and signs in.
- "Call AskToConnect with what you're after in natural language" → "Call AskToConnect with query set to what you're after in natural language" — AskToConnect searches when given query; given a connector it shows the Connect card and ends the run.
- "don't reinstall." → "don't ask to connect it again." — Atlas installs nothing: AskToConnect's search mode is the catalog search (query), and its Connect card (connector) is how the user connects and signs in.
- "If a server reads needsAuth, go to step 4." → "If one of its connections reads needs_reconnect in GetDynamicTools, go to step 4." — GetDynamicTools reports each connection as connected or needs_reconnect (atlas/tools/discovery_tools.py); Atlas has no servers reading needsAuth.
- "install it (step 3)." → "connect it (step 3)." — Atlas installs nothing: AskToConnect's search mode is the catalog search (query), and its Connect card (connector) is how the user connects and signs in.
- "**Only related plugins match**" → "**Only related apps match**" — Atlas has no plugins; its catalog is the apps it can connect.
- "## 3. Read the detail, then install" → "## 3. Connect it" — Atlas has no plugin detail or install step; the Connect card is the whole step.
- "Install a missing connector with AskToConnect without asking" → "Ask for a missing connector with AskToConnect (its id as connector, and why) without asking" — Atlas installs nothing: AskToConnect's search mode is the catalog search (query), and its Connect card (connector) is how the user connects and signs in. A Connect card takes the provider id and why.
- "several plugins fit" → "several apps fit" — Atlas has no plugins.
- "or the plugin has no connector. If you ask, install on your next turn." → "or the app has no connector. If you ask, call it on your next turn." — Atlas has no plugins and installs nothing.
- "Call AskToConnect with the provider id, never a display name." → "Call AskToConnect with the id the search gave as connector, never a display name." — Each search match gives the id a Connect card takes.
- "Newly installed tools and skills become available on your NEXT message, not the same one." → "A newly connected app's tools are there when the work resumes after the user connects." — Connecting, or Not now, resumes the same work (atlas/api/connect_cards.py); nothing is installed.
- "The connect card is host-authored. You cannot compose one: your reply has no connector content type." → "Only AskToConnect shows a Connect card; never write a connect link or button yourself." — Atlas's replies have no content types; the card is AskToConnect's alone.
- "So after an install there is usually nothing to do here. Call AskToConnect only when a connector that was already installed reads needsAuth, or an MCP tool call fails with an auth error. Pass the stable server id from GetDynamicTools, never a display name." → "So after the card there is usually nothing to do here. Call AskToConnect only when a connector that was already connected reads needs_reconnect in GetDynamicTools, or its tool fails with an auth error. Pass its provider id, never a display name. When it is connected but the work needs another account or workspace, name it in account or workspace." — Atlas has no installs or server ids: AskToConnect takes a provider id, and account or workspace when the work needs another connection (atlas/tools/ask_to_connect.py).
- "Once the card is up, finish any unrelated work and end your turn: the user authorizes in place and you are resumed automatically, so don't ask them to report back. Afterwards you can confirm with GetDynamicTools." → "The card ends your turn, so finish any unrelated work before you call it. The user connects in place, or picks Not now, and either one resumes this work, so don't ask them to report back. Afterwards confirm with GetDynamicTools, and carry on with whatever access there is." — The call itself ends the run, so unrelated work comes first; Connect and Not now both resume this work (atlas/api/connect_cards.py).
- "reach it through your computer's browser." → "reach it through the cloud computer's browser, with the user signing in on Take over." — In Atlas "your computer" reads as the user's Mac; the browser Atlas drives is the cloud computer's, and a sign-in goes to the user on Take over.
