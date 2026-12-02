# MCP App cards run sealed and call back through the engine

An MCP server can ship an interactive app with a tool (an MCP App: the tool's `_meta.ui.resourceUri`
names a `ui://` page). Grok Bot shows one in the chat under the reply and lets it call its
server's tools (`readMcpAppResource`, `callMcpAppTool`). Atlas now does too, for its custom and
hosted MCP connections, and keeps the page away from everything Atlas holds:

- **Read where the call ran.** When a chat's MCP step's tool names an app, the engine reads the page
  from the same server with the same sign-in and keeps it, with the tool's arguments and its
  CallToolResult as the server sent it (`content`, `structuredContent`, `_meta`), as the step's MCP
  App card (`atlas/tools/mcp_app_cards.py`). Only an HTML page of at most 2 MB is kept; anything
  else leaves the step as it was. A page is kept once per connection, address and content, and a
  chat's cards are listed with each page once, however many steps show it.
- **Sealed, opened only to what it declared.** Main serves the page on its own `atlas-page:`
  address under the sealed policy (no network, no forms, no frames, no WebRTC), opened to exactly
  the https origins the app declares in `_meta.ui.csp`: `connectDomains` for what it reaches,
  `resourceDomains` for scripts, styles, pictures, fonts and media (`main/sealed-pages.ts`
  `serveApp`, which keeps app pages apart from its other sealed pages, on an address of their
  content so one app's cards share it; a page waiting for a frame stays until each frame has
  loaded it, or five minutes, since a chat opens all its app cards at once). The engine and main
  each drop anything that isn't an https origin. The frame is
  sandboxed `allow-scripts allow-pointer-lock`, never same-origin, so the page has no
  `window.atlas`, no socket and no key. The website shows none: its pages are blob addresses that
  carry no policy of their own.
- **One conversation, Grok Bot's.** The window answers the MCP Apps messages Grok Bot's host does
  (`renderer/app/cards/mcp-app-host.ts`): it starts the app inline, tells it the tool's input and
  answer, grows its frame to at most 800 px, and opens a link only right after the user's click in
  the app. It hears only its own frame.
- **Its tool calls come back through the engine.** A call the app makes goes only right after the
  user's click in it, to `mcp_app.call_tool`, which runs it only for a tool its connection has
  switched on, with arguments its schema takes, and only when Atlas's own effect check of the call
  (`mcp_effects`, the one the model's custom MCP calls get) reads it as a read. A server's
  annotations decide nothing, as everywhere in Atlas. A change, send or spend is refused to the
  app with words to ask Atlas in the chat, where Auto Review, the card and the floor apply. What a
  call answers, the server's CallToolResult unchanged, goes to the app alone, never to the model.
  A click lets the app make a few calls (three), one at a time; another click gives it more. The
  engine also runs one call a card at a time and at most ten a minute, so an app that keeps asking
  can't run up effect checks and calls to its server.

## Considered options

- **Run the app's writes too, as Grok Bot does for the person:** a click in a vendor's page would
  then change the user's data with no card Atlas reviewed; the chat already does that work with
  review.
- **Trust the tool's `readOnlyHint`:** old Atlas found paid reveals annotated read-only.
- **No network for apps at all:** most apps load their scripts from their own CDN and call their
  own API, so most would show blank.

## Consequences

- An app reaches the origins it names, under the user's view. What it shows of the tool's answer
  it had already.
- Atlas's own REST connectors (Figma, Notion) have no MCP App; only MCP connections do.
