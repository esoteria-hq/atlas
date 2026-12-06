# A self-hosted Atlas connects Slack through Esoteria's built-in app

Status: accepted (2026-12-04). The return page's address is superseded by
`docs/adr/2026-12-06-slack-returns-through-the-website.md`: it is
`https://esoteria.ai/api/slack/return`.

Google and Microsoft connect with one click on the Mac download through Esoteria's desktop apps
(`docs/adr/2026-12-04-a-self-hosted-atlas-connects-google-and-microsoft-through-esoterias-built-in-app.md`).
Slack still asked the user to make a Slack app from Atlas's manifest and paste its token, because
Slack's sign-in returns only to https and a Self-hosted Atlas has only `http://127.0.0.1`. Slack
also refuses an http return address on an app anyone may install, so a loopback return like
Google's isn't open to it.

## Decision

- **A second Slack app, for the desktop.** "Atlas for Mac" asks for Atlas's user scopes only, has
  PKCE on (a public client, no secret) and token rotation off. Its client ID reaches the engine
  as the other desktop IDs do, as `SLACK_DESKTOP_CLIENT_ID`
  (`docs/adr/2026-12-04-the-signed-mac-app-carries-esoterias-desktop-app-ids.md`).
- **Its sign-in returns through Esoteria's https page.** The return address is
  `https://atlas.esoteria.ai/slack/return`. The engine appends its port to the state
  (`v1.<profile>.<random>.<port>`), and the page sends the browser on to
  `http://127.0.0.1:<port>/` with the same `code`, `state` and `error`. The engine takes that
  return at its root as it takes Google's, and accepts only the exact state it handed out. The
  page sees a code it can't use: exchanging it needs the PKCE verifier, which never leaves the
  engine. Slack's entry says this as data (`BuiltInApp.returns` is a `ReturnThrough` address
  where Google and Microsoft have a `Loopback` host).
- **The exchange names the client by its ID alone.** It sends the `code_verifier` and the same
  https return address, and no secret. With rotation off the token has no refresh token and no
  expiry, so it is kept as a pasted token is. If Slack ever does return a refresh token, Atlas
  keeps it and refreshes by the client ID.
- **The same precedence as Google:** Esoteria's hosted Slack app, then the user's own token, then
  the built-in app. The drawer shows Connect alone and folds the manifest and token under "Use
  your own Slack app instead".

## Considered options

- **PKCE on the hosted Slack app.** PKCE can't be turned off once it is on, and Slack ends a PKCE
  app's refresh tokens after 30 days, so every hosted user would have to reconnect each month.
- **An http or custom-scheme return.** Slack refuses both for an app anyone may install.
- **Pasted token only** (the earlier way). It still works, but most users stop at Slack's app
  console.

## Consequences

- Until Slack lists the app in its Marketplace, Slack lets it read at most 15 messages a minute of
  channel history (`conversations.history`, `conversations.replies`). A user who wants full speed
  makes their own app under the disclosure: Slack doesn't limit an internal app that way.
- Connecting Slack needs Esoteria's return page to be up. Nothing else about the connection
  passes through Esoteria: the token exchange and every API call go from the engine to Slack.
