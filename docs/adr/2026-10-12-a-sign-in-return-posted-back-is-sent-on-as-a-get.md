# A sign-in return posted back is sent on as a GET

Copper's sign-in sends the rep's browser back to Atlas's return address with a POST, its code and
state in a form (developer.copper.com/introduction/oauth/flow.html, 2026-10-12), where every other
provider sends a GET with them in the query. The gateway answers `POST /oauth/callback` without a
token, reads at most 8 KB of an `application/x-www-form-urlencoded` body, and sends the browser on
with a 303 to `GET /oauth/callback` carrying the form's `code`, `state`, `error` and
`error_description` alone; that GET then goes the way every return goes, forwarded to the profile
its state names, which accepts only a state it handed out (`docs/adr/2026-10-09-the-gateway-forwards-sign-in-returns.md`).
A body too long, or not a form, gets the expired-link page. No profile ever takes a POST without a
token, and nothing about profiles is told by the redirect, which only repeats what was posted.

## Considered options

- **Forwarding the POST to the profile its state names.** Rejected: the gateway would have to read
  and replay the body to find the state, and each profile would take a token-free POST, a second
  door into every profile where the redirect needs none.
- **Asking Copper for a GET return.** Its docs offer none; Copper registers each app's return
  address by email, so it can't be tried before Esoteria registers.

## Consequences

- The gateway's token-free sign-in return takes a POST too, answered only with a redirect or the
  expired-link page. The code then rides the GET's query as every provider's does, which Caddy's
  log filter already drops.
- An engine reached without the gateway (development) refuses a posted return; Copper's sign-in
  needs Esoteria's registered https return address anyway.
