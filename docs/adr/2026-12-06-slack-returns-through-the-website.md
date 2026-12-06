# Slack's sign-in returns through the website

Status: accepted (2026-12-06).

Connect Slack on a self-hosted Atlas signs in through Esoteria's "Atlas for Mac" Slack app, whose
sign-in comes back through an https page that sends the browser on to the engine
(`docs/adr/2026-12-04-a-self-hosted-atlas-connects-slack-through-esoterias-built-in-app.md`). That
page was built into the hosted Atlas's gateway, at `https://atlas.esoteria.ai/slack/return`. The
gateway was never deployed with it, and the hosted Atlas is being retired, so Connect Slack failed
and would fail again once that server is gone.

## Decision

- **The page is the website's.** Slack's return address is `https://esoteria.ai/api/slack/return`,
  a Vercel function in esoteria-hq/esoteria-site (`atlas-site/site/api/slack/return.js`). It does
  what the gateway's page did: a GET whose state is `v1.<profile>.<64 hex>.<port>`, the port 1024
  to 65535, is sent on by a 303 to `http://127.0.0.1:<port>/` with only `code`, `state`, `error`
  and `error_description`, uncached and with no referrer; anything else gets the expired-link page.
  It keeps and logs nothing. The code is useless without the PKCE verifier, which never leaves the
  engine.
- **The "Atlas for Mac" Slack app lists both addresses** while Atlas 0.1.10, which sends the old
  one, is still in use. The old one can go from the app's Redirect URLs once 0.1.10 is no longer
  supported.

## Considered options

- **Deploy the gateway.** It would bring every other gateway change since its last deploy, and the
  page would break again when the hosted Atlas is switched off.
- **A static page with a script.** It works only with JavaScript on and can't send the no-store and
  no-referrer headers. The website already runs a function (`/api/repo`).
