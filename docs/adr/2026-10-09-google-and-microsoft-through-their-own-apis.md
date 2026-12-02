# Google and Microsoft through their own APIs, not MCP or a terminal

The current approval boundary is `docs/adr/2026-10-15-requests-authorize-ordinary-work.md`:
supported requested content/file edits can run within checked scope, while outbound,
protected, explicit review-first and unknown generic effects retain review or refusal.
Provider API, identity and token decisions remain in effect. The original decision below is
historical.

Atlas reaches a rep's Google and Microsoft connections only through its own tools calling Google's
REST APIs and Microsoft Graph. A few named tools cover daily sales work. One general tool per
provider reaches every other product: the model first searches the provider's published catalogue
of API methods (Google's Discovery documents, Graph's metadata), then calls a method. Reads through
the general tool run straight away. Every change through it is proposed as an approval card,
because code can't tell whether an arbitrary change reaches another person (sharing a doc emails
the person it's shared with). The outbound gate lives in our code, where no model mistake and no
hostile email can skip it.

## Considered options

- **MCP servers.** Google's Workspace MCP servers are a developer preview, their Gmail server has
  no send tool, and none of them deliver events. Microsoft's mail and calendar MCP servers (Work
  IQ) need a Microsoft 365 Copilot licence and admin setup at every customer company.
- **A terminal with a CLI (`gws`), the Hermes way.** It covers every Google API, but Google
  doesn't support it officially, it is pre-1.0, and Microsoft retired its own Graph CLI on
  2026-08-28. A shell holding the rep's tokens can send mail without a card, and Atlas reads
  strangers' email all day. Old Atlas refused a terminal for the same reason (its ADR-120).
- **A connection platform (Composio, Nango, Pipedream).** It would hold every rep's tokens and
  some would see their mail. Composio checks Gmail on a timer (up to 15 minutes) rather than
  being told, and Google's yearly security assessment applies whoever holds the client.
