# The gateway forwards sign-in returns without a token

When a rep connects Google or Microsoft, the provider sends their browser back to
`GET /oauth/callback`, which carries no rep token. The gateway lets this one path through: it reads
the profile from the return's routing state (`v1.<profile>.<64 hex random>`) and forwards it to
that profile if it is registered. The profile then accepts it only if it handed out that exact
state, once, in the last 10 minutes. Everything else, at the gateway or the profile, gets the same
expired-link page and counts toward the gateway's throttle, so the page reveals nothing about
which profiles exist. The one-time code in the query is kept out of every log: the gateway logs
paths only, `atlas serve` runs without an access log, and Caddy's error log drops it.

## Considered options

- **An HMAC-signed state checked at the gateway (old Atlas ADR-113).** Rejected: the gateway, the
  process facing the internet, would need a copy of a secret every profile also holds, kept in
  sync through `set-key`. The profile's one-use, 10-minute record of the states it handed out
  already authenticates the return; the signature would only keep forged returns from reaching a
  profile, which answers them as cheaply as the gateway would.
- **A per-profile return address.** Rejected: each would have to be registered with Google and
  Microsoft, for every rep.
