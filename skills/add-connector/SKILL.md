---
name: add-connector
description: "Walk through connecting a new MCP connector — search the catalog, then connect it on its Connect card."
---

# Add a connector

Help the user connect a new MCP connector — an integration like Linear, Notion, GitHub, or Slack — so you can use it on their behalf. Say "connector" to the user — "plugin", "MCP server", and "plugin id" are plumbing vocabulary. Work through the steps below, adapting to whatever the user has already told you.

## 1. Figure out what they want to connect
- If the user named a service (as an argument to this workflow or anywhere in their message), use that.
- If they ask what Atlas can connect without naming a service, call AskToConnect with `query: ""` to get up to 3 companion-first suggestions, offer those in one question widget (or one short line if only 1), and act only on their pick.
- Otherwise, ask which service they want to connect with one short reply, then wait for their reply.

## 2. Find it (AskToConnect)
Call AskToConnect with query set to what you're after in natural language — the service name works.
The catalog is the apps Atlas can connect. A search shows no card and your run carries on; each match gives its id, whether it is connected, and whether it is available in this build.
- **`connected=yes`**: don't ask to connect it again. Check what's behind it — GetDynamicTools shows the same runtime view across everything. If one of its connections reads needs_reconnect in GetDynamicTools, go to step 4. Otherwise tell the user it's already connected and offer to manage it instead (e.g. save usage instructions with memory, or reconnect a stuck one with the Connect card (AskToConnect)).
- **`connected=no`**: connect it (step 3). If several entries plausibly match an ambiguous name, ask with SendToUser (type widget), listing only the real matches and let the user pick — never invent options.
- **`available=no`**: Atlas knows the service, but it can't be connected in this build (the match's reason says so). Tell the user this plainly, and name the closest available match as a substitute. A match with connects_on connects from its tile on the Connectors page, not a Connect card, so point the user there.
- **Only related apps match**: the catalog has no connector for the service itself. Tell the user this. Name the closest match as a substitute, and tell the user what it cannot do. If the user wants the service itself, go to step 5. A package that is not in the catalog, and that the service does not publish, is not vetted. Tell the user this before you add it.
- **Nothing matches**: go to step 5.

## 3. Connect it
- Ask for a missing connector with AskToConnect (its id as connector, and why) without asking; its connect card is the ask. Ask with SendToUser (type widget) first only when the user named no service and several apps fit (Gmail or Outlook, Google or Outlook Calendar), or the app has no connector. If you ask, call it on your next turn. Before calling it, write the answer and preparation you can give without the app: the call ends the run and you call no tool after it.
- Call AskToConnect with the id the search gave as connector, never a display name.
- A newly connected app's tools are there when the work resumes after the user connects.

## 4. Authentication is tool-driven
- Only AskToConnect shows a Connect card; never write a connect link or button yourself.
- So after the card there is usually nothing to do here. Call AskToConnect only when a connector that was already connected reads needs_reconnect in GetDynamicTools, or its tool fails with an auth error. Pass its provider id, never a display name. When it is connected but the work needs another account or workspace, name it in account or workspace.
- Never paste an authorization link into chat, and never reach the same service another way while its authorization is pending.
- The card ends your turn, so finish any unrelated work before you call it. The user connects in place, or picks Not now, and either one resumes this work, so don't ask them to report back. Afterwards confirm with GetDynamicTools, and carry on with whatever access there is.
- A Connect card works only in a chat. In a routine, a wake-up or a check, report it stuck with PublishResultCard (stuck_fix connect and the connector).

## 5. No catalog match
Atlas can't do this step yet: adding a connector from chat
- If the user has the service's own remote MCP endpoint (an https URL from its docs), you can add it directly: confirm with SendToUser (type widget), then call AddMcpServer with the remote `url`, passing any auth token in the `headers` argument (never embed credentials in the URL). Ask the user for the token rather than guessing. If you only have a link, open it first with WebFetch to find the endpoint.
Atlas can't do this step yet: adding a connector from chat
- If instead the server runs as a local command (an `npx` or `uvx` line from its docs), add it the same way, passing AddMcpServer's `command`, `args`, and `env` instead of a `url`. Install anything the command needs with terminal first.
- The user can add a hosted MCP server (an https URL) themselves under Custom MCP on the Connectors page; give them the endpoint URL from the service's docs. A local npx or uvx command can't be added.
- If there's no connector, no endpoint, and no command, tell the user it isn't available to connect yet rather than pretending. If it's just a website behind a login, you can instead reach it through the cloud computer's browser, with the user signing in on Take over.

## Wrap up
Once it's connected, confirm in a short reply and, when useful, offer a first concrete thing you can now do with the new connector.
