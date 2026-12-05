# A self-hosted Atlas connects Linear and GitHub in one click and takes keys

Status: accepted (2026-12-04).

Google, Microsoft and Slack connect with one click on the Mac download through Esoteria's desktop
apps
(`docs/adr/2026-12-04-a-self-hosted-atlas-connects-google-and-microsoft-through-esoterias-built-in-app.md`,
`docs/adr/2026-12-04-a-self-hosted-atlas-connects-slack-through-esoterias-built-in-app.md`).
Linear and GitHub still asked a Self-hosted user for an app of their own, and GitHub offered no
way at all. Figma, Pipedrive and Notion asked for an own app too, though each vendor hands any
user a personal key in a minute. No user should have to make an app.

## Decision

- **Linear: a built-in app like Microsoft's.** Esoteria's "Atlas for Mac" Linear app is a public
  client with PKCE. Its client ID reaches the engine as `LINEAR_DESKTOP_CLIENT_ID`. Its return
  address is `http://localhost:<port>` at the engine's root (`Loopback("localhost")`); the app
  registers exactly `http://localhost:8700` and `http://127.0.0.1:8700`, the installer's port,
  because Linear may match the port too. The exchange, each refresh (24-hour access tokens,
  30-day refresh tokens renewed on each refresh) and the sign-out send the client ID or the token,
  never a secret.
- **GitHub: a built-in OAuth app that signs in by code.** "Atlas for Mac" is a GitHub OAuth app
  with the device flow on and token expiry off, its client ID `ATLAS_GITHUB_DESKTOP_CLIENT_ID`
  (GitHub's secrets can't start with `GITHUB_`). GitHub takes no loopback return from a desktop
  app with no secret, so nothing comes back: the start answers a code, the drawer shows it with
  Open GitHub, and the engine asks GitHub as often as it says (slower after `slow_down`) until the
  code is entered, runs out or is refused. The entry says so as data (`BuiltInApp.returns` is a
  `DeviceFlow`), and the sign-in is its own state (`DeviceSignIn`: waiting, then connected,
  expired or refused). It asks for `repo read:org`, the least Atlas's GitHub tools need.
- **A pasted key beside the sign-in.** Linear, GitHub, Figma, Pipedrive and Notion connect by
  `sign_in_or_key`, as Stripe does. How each vendor takes its key is data on its entry
  (`PastedKey`: the prefix its keys start with, the header and the word before the key), so a
  key that isn't the vendor's is refused unsent, and the key is checked with the read a sign-in
  makes to learn whose account it is. The connection is the account a sign-in makes, with the
  sign-in's scopes, so every tool reaches it alike, and each request takes its headers from the
  connection (`Line.presents`): Linear's key goes alone, Figma's in `X-Figma-Token`, Pipedrive's
  in `x-api-token` at the company's own address, GitHub's and Notion's as a Bearer.
- **The same precedence as before:** Esoteria's hosted app, then the user's own app or a pasted
  key, then the built-in app. With the built-in app, Connect is one click, and the other ways
  fold under "Use your own Linear app instead" and "Paste a key instead".

## Considered options

- **GitHub through a GitHub App with a loopback return.** A GitHub App's sign-in needs its client
  secret, which a downloaded app can't keep; the device flow needs none.
- **One route per vendor for keys (an if per vendor where the token goes on a request).** Each new
  vendor would add a branch in several places; the presentation as data adds a line.
- **Asana by its personal access token.** Asana's MCP server takes only tokens issued to a
  registered MCP app, so a key can't drive the route Atlas uses; Asana stays a sign-in.

## Consequences

- A connection through the OAuth app, or a pasted GitHub token, carries GitHub's OAuth scopes,
  which a GitHub App's token never does, so it lists the user's own repositories
  (`/user/repos`), never the App's installations. The GitHub App's events and routines (its
  webhook, the route broker's installations, `performed_via_github_app`) don't reach such a
  connection.
- A pasted key never refreshes and is never revoked by Atlas: removing the connection forgets it,
  and the user deletes it at the vendor. A key the vendor stops taking marks the connection for
  reconnecting at once.
- A Notion key is an internal integration: it reads only the pages the user shares with it, which
  its one line says.
