# A self-hosted Atlas connects Google and Microsoft through Esoteria's built-in app

Status: accepted (2026-12-04).

A Self-hosted Atlas connects Google and Microsoft through the user's own app
(`docs/adr/2026-11-30-a-self-hosted-atlas-connects-apps-through-the-users-own-app.md`): a few
minutes in each vendor's console before Connect works. For the official Mac download that is the
step most users never get past. Both vendors let a desktop app sign in through a loopback return
address on the user's own computer, with no server of Esoteria's in between.

## Decision

- **The Mac download carries Esoteria's desktop apps.** Google's is a Desktop app client, whose
  secret Google says isn't confidential; Microsoft's is a public client with no secret. The signed
  build puts them in the engine's key file as `GOOGLE_DESKTOP_CLIENT_ID`,
  `GOOGLE_DESKTOP_CLIENT_SECRET` and `MS_DESKTOP_CLIENT_ID`; the source names only the keys
  (Google's API terms forbid embedding developer credentials in open-source code). Each connector
  entry names its keys and its loopback host as data (`NativeConnector.built_in`).
- **One client per provider, by precedence:** Esoteria's hosted app (the key file's existing
  names, returning through the server's public address), then the user's own app saved in the
  profile, then the built-in desktop app (`ClientSource` in `integrations.providers`). Saving an
  own app takes over from the built-in one; removing it hands back. Hosted Atlas is unchanged.
- **The return address follows from the source** (`api.sign_ins.return_address`). Through the
  built-in app it is the engine's port with no path: `http://127.0.0.1:<port>` for Google, whose
  desktop clients take the bare loopback address, and `http://localhost:<port>` for Microsoft,
  where Esoteria registers `http://localhost` under Mobile and desktop and Microsoft matches any
  port. The browser asks for that address at the root, so the engine takes a sign-in's return at
  `GET /` too, with no token, its state checked
  as at `/oauth/callback`.
- **No secret goes from a public client.** A token request names the client by its ID alone when
  it has no secret (`oauth._client`); Microsoft refuses a secret sent from a public client.
- **The drawer shows Connect alone** where the built-in app signs in, with the own app's steps
  under "Use your own Google app instead" (Microsoft's likewise), for anyone past Google's user
  cap or whose company wants its own app (`own_app.built_in` on the wire).

## Considered options

- **Own app only** (the earlier decision): no cap and no review, but most users stop at the
  vendor's console.
- **Esoteria's hosted web app through the gateway**: puts Esoteria's server between the user and
  their mail, which a Self-hosted Atlas exists to avoid.
- **A broker's apps**: rejected on 2026-11-30 for the same reason.

## Consequences

- Google holds an unverified app to 100 users for its whole life, counted across everyone who
  signs in, until Esoteria's app passes Google's verification; past it, users take the own app
  under the disclosure. Google's sign-in warns that the app isn't verified until then.
- A Microsoft work account whose company limits user consent needs its IT admin to approve the
  app; the drawer's admin message still applies.
- Users see Esoteria as the app's publisher, so Esoteria completes Microsoft's publisher
  verification and Google's brand verification for the desktop apps.
- The engine answers `GET /` without the token; anything there but a sign-in with a live state
  gets the expired-link page.
