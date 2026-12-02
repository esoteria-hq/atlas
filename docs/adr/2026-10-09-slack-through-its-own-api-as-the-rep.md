# Slack through its own API, signed in as the rep, with one Esoteria app

The mandatory approval-card clauses are superseded by
`docs/adr/2026-10-10-the-reps-request-authorizes-execution.md`.
Provider API, identity and token decisions remain in effect. The original text below also
describes the current runtime until the execution-policy migration lands.

Atlas reaches a rep's Slack only through its own tools calling Slack's Web API with a user token
from one publicly distributed Slack app that Esoteria owns. Signing in as the rep, not as a bot,
lets Atlas see what the rep sees without being invited anywhere, nothing about it appears in the
workspace, and what it sends goes out under the rep's name once they approve the card. One app for
every company is the only road to Slack's Marketplace, which asks for 10 active installs of that
same app before review.

## Considered options

- **Slack's MCP server** (generally available 2026-02-17). Only Marketplace and internal apps may
  use it, it delivers no events, and its send tool posts at once, so the outbound gate would rest
  on the model.
- **An internal app per customer company**, made from a manifest we hand them. Full reading speed
  now, but every company's admin has to set it up, those installs never count toward listing, and
  moving everyone to Esoteria's app later means every rep signs in again.
- **A bot token** (old Atlas's ADR-063). The bot has to be invited to each channel, which everyone
  sees, and its replies come from a bot. Old Atlas moved to a user token for these reasons (its
  ADR-111).
- **Hermes's Slack**: a place to talk to the agent, over Socket Mode, which listed apps may not
  use. Not what a rep needs.

## Consequences

- Until the app is listed, Slack lets it call `conversations.history` and `conversations.replies`
  once a minute, 15 messages at a time, in other companies' workspaces (since 2025-05-29).
  `search.messages` isn't limited that way, so Atlas searches first and reads whole conversations
  only when asked.
- Slack's API terms forbid long-lived copies of Slack messages. Atlas reads live and keeps nothing
  beyond what a session's tool results hold.
- The app has token rotation on: user tokens expire after 12 hours and each refresh token works
  once. Slack can't turn rotation off again. PKCE stays off, because an app with PKCE turned on
  becomes a public client whose refresh tokens die after 30 days.
- When proactivity comes, Slack sends every workspace's events to the app's one Request URL,
  signed with one app-wide secret. The gateway's door for them must route by workspace and member,
  not by a secret per subscription as `docs/adr/2026-10-09-events-arrive-by-push.md` assumes for
  Google and Microsoft.
