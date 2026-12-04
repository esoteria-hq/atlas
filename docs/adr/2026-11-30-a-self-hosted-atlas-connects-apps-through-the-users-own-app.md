# A self-hosted Atlas connects apps through the user's own app

Status: accepted (2026-11-30, ESO-625).

A Self-hosted Atlas has no key file, so no native connector that signs in through an app Esoteria
registered with the vendor has a client there. Its tile was left off the Connectors page. Using
Esoteria's apps instead would need each vendor's review, and would put Esoteria between the user
and their mail. Renting a broker's apps (Composio) would put the broker there; the developer
rejected it on 2026-11-30. The plan: `.scratch/own-app-connections/spec.md`.

## Decision

- **The user registers their own app, as Hermes Agent does.** On an Atlas with no client of
  Esoteria's for a native connector whose entry has `OwnAppSteps`, the Connectors page shows the
  vendor's steps, the return address to register and the scopes to add, and takes the app's client
  ID and secret. To the vendor it is the user's own private app, so no review applies. Every
  native tool, the Rolodex and briefs work as with Esoteria's app, as only the client changes.
- **Offered where Esoteria's client isn't, with no self-hosted flag.** A connector set up with
  Esoteria's client never offers an own app, so hosted Atlas is unchanged.
- **The secret stays in the profile.** One 0600 file per provider in the credentials folder,
  written like a connection's tokens; the desktop sees only the client ID.
- **The return address is `http://localhost:<port>/oauth/callback`.** The vendors take plain http
  only for `localhost`, and Notion, HubSpot and Xero refuse `127.0.0.1`, which the engine binds.
- **Replaced or removed only while nothing is connected through it**, since a connection's next
  refresh would fail with another client.
- **Only where the vendor takes it.** Google, Microsoft, Notion, Linear, Figma, HubSpot,
  Salesforce and Xero have steps. QuickBooks' production keys take only https; a Pipedrive app goes
  live only with a public callback; Reddit needs its approval for any API access; GitHub's routines
  read the GitHub App's own client; Link needs Esoteria's Link app.
- **Slack's own app gives a token, not a client.** Slack takes only https return addresses, so
  the user makes their app from Atlas's manifest (Atlas's user scopes, no bot, token rotation
  off), installs it, and pastes the User OAuth Token it shows. Atlas checks it as a sign-in's
  return does (`auth.test`, `users.info`) and keeps it as a Slack connection with no refresh
  token and no expiry, so every Slack tool works unchanged. It is the own app's second kind on the
  wire (`own_app.kind`: client or token), not a key, so the connection is the same Slack
  connection a sign-in makes and hosted Atlas, whose Slack offers no own app, shows nothing new.

## Consequences

- A self-hosted user spends a few minutes in each vendor's console before Connect works. Google's
  sign-in warns that their own app isn't verified, and an External Google app left in Testing ends
  the sign-in after 7 days, so the steps say to publish it.
- An own app's return reaches only a browser on the computer the engine runs on.
- A Slack token Slack stops accepting (the app uninstalled, the token revoked) has nothing to
  refresh with: the connection asks for a new token, pasted in the same drawer. The manifest
  subscribes to no events (they would need a public https address), so Slack tells a
  self-hosted Atlas of nothing new.

## Later (2026-12-03)

The developer decided the own app stays the way a downloaded Atlas connects Google until Google
verifies Esoteria's app. Esoteria's Google app holds a lifetime cap of 100 users while unverified,
shared with hosted Atlas, so building it into the open-source Atlas before then would let anyone
use up hosted customers' places. Once verified, the signed Mac app carries Esoteria's installed-app
client and Google connects in one click, the own app moving under Advanced. The client goes into
the signed build, not the source: Google's API terms say developer credentials may not be embedded
in open-source projects (developers.google.com/terms, 4(b)(1)). Microsoft has no such cap, so its
one click (a public client, no secret) can come first.

## Later (2026-12-04)

The official Mac download carries Esoteria's desktop apps for Google and Microsoft, so both connect
with Connect alone, and the own app moves under "Use your own Google app instead"
(docs/adr/2026-12-04-a-self-hosted-atlas-connects-google-and-microsoft-through-esoterias-built-in-app.md).
The client IDs stay out of the source, in the signed build's key file.

This replaces the wait above: the developer decided on 2026-12-04 that Google's 100-user cap is
acceptable until Google verifies Esoteria's app, so Google gets one click now, beside Microsoft.
