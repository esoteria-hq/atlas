# The gateway bounces a Mac's Slack sign-in

A user running Atlas on their own Mac should connect Slack in one click, through Esoteria's Slack
app "Atlas for Mac", with no Slack app of their own to make. Slack sends a publicly distributed
app's sign-in back only to an https address, and the Atlas on a Mac listens at loopback
(`http://127.0.0.1:<port>`), which has none. So "Atlas for Mac" registers one redirect URL,
`https://atlas.esoteria.ai/slack/return`, and the gateway there only bounces the browser on to the
Mac.

`GET /slack/return` goes without a token. Its state is a sign-in's state with the Mac engine's
port after it, `v1.<profile>.<64 hex random>.<port>`, the port 1024 to 65535. The gateway answers
a 303 to `http://127.0.0.1:<port>/?` with Slack's `code`, `state`, `error` and
`error_description` alone, with `Cache-Control: no-store` and `Referrer-Policy: no-referrer`. It
never reads the profile the state names, reaches no profile and keeps nothing. Any other state,
or any other method, gets the expired-link page every bad sign-in's return gets, and counts toward
the throttle (`docs/adr/2026-10-09-the-gateway-forwards-sign-in-returns.md`). The log line names
the path and the status only, as for every sign-in's return.

The page holds no secret. The Mac started the sign-in with PKCE and keeps its verifier, so a code
read off the redirect, by anyone, can't be traded for a token; and the Mac's engine accepts only a
state it handed out, as a profile does.

## Considered options

- **A Slack app of the user's own, returning to loopback.** Slack allows `http://localhost` only
  for an app that isn't distributed, so each user would make and install their own app: the setup
  "one click" is meant to remove.
- **A custom URL scheme (`atlas://`).** Slack's redirect URLs must be https for a distributed app.
- **Relaying the code server-side to the Mac.** The server would hold codes and need a way to reach
  each Mac; the bounce needs neither.

## Consequences

- The Mac's engine must listen at `127.0.0.1` on the port it put in the state when Slack returns,
  and take the return at `/`.
- Every Mac's Slack sign-in passes through atlas.esoteria.ai: when it is down, connecting Slack
  on a Mac fails, though an Atlas already connected keeps working.
