# A press reads the connected app on screen

When the user presses Compose over a page of an app they connected (a HubSpot deal, the Stripe
dashboard), the press tells the model which connection the page belongs to, on a line of its own
after the screen line:

```
Connected app on screen: HubSpot (connected as jordan@northwind.io). For figures and records on this page, read them through its tools; the picture may round or cut them.
```

The page's app comes from its address, its host read as a browser reads it
(`atlas.app_sites.app_of`: `https://evil.io\@app.hubspot.com/` opens evil.io, so it is no app's),
and only a connection that works is named: one that needs reconnecting, a finance app the profile
switched off, or no connection at all adds no line (`atlas.compose.compose.connected_app`). A
window Atlas doesn't look at keeps no address, so it names no app either.

An account is named by its plain email address alone, as the `[Connected when sent: …]` line names
it, never by the app's own words for it: a HubSpot portal's or Stripe account's name is whatever
its admin typed, line breaks included, and it would reach the model as a line of its own. An
account without a plain address leaves the app named alone (`Connected app on screen: HubSpot.`).
With HubSpot accounts in several portals, the one whose hub id the page's address names
(`/contacts/<hub id>/…`) is the one named; all of them when it names none of theirs.

This is Grok Bot's rule, which its code states: "Before the first browser subagent for a service,
confirm that the service has no connector" (`CONNECTOR_STEP_LINE`,
`~/code/atlas-studies/grokbot/prompts/real-system-prompt/source-ce1748b/grok-bot-harness/src/runner/prompt-sections/box-prompt.ts:14`),
and its `no-connector-fallback` skill says why for a screen: "prefer pulling the data through it
(CSV/export or raw query results) over reading charts or tables off the screen, which you are
unreliable at" (`~/code/atlas-studies/grokbot/TOOL-ORDER.md:36-37`). A dashboard rounds ("4.2K")
and a picture cuts off; the connection holds the record.

Only a press gets the line. It describes the front window when the key went down, and only a press
has one: a chat's words come from Atlas's own window, and words spoken over that window are read
with Atlas's page, never an app's site (`atlas.api.on_screen.as_heard`). The chat already carries
Grok Bot's rule in full, connector before browser, in its "Where you work" section
(`atlas/harness/chat_sections.py`: "The browser is only for services with no connector").

## Considered Options

- A rule in Compose's prompt ("when a connected app is on screen, use its tools"): rejected; the
  model would have to match the address to a connection itself, and the prompt is frozen per
  session while the screen changes per press.
- Name the connection on chat runs too: rejected, as above; a chat run has no front window.
- Name a connection that needs reconnecting, so the model asks to reconnect: left for V8 (c), the
  Connect card on a press, which waits on ESO-106.
- Match a native Mac app (Slack, Notion) by its name: left for later; the desktop sends the app's
  name and no bundle id, and HubSpot and Stripe, the apps this was asked for, are read in the
  browser.
