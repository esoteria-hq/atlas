# Feed addresses keep their public query string

The feed reader on the cloud computer now keeps a query string that is part of a public feed's
address (YouTube's `channel_id`, Google News's `q`, WordPress's `?feed=rss2`) and refuses an
address that carries a sign-in or a query naming a key, token, secret, password or signature. It
used to refuse every query string, which made many of the most common public feeds unreadable to
the rep even though nothing about them is private. Everything else in
`docs/adr/2026-10-11-feeds-use-anonymous-public-sockets-on-the-isolated-computer.md` stands: no
browser, no cookies or authorization, public addresses only, the same checks on every redirect.

## Considered options

- **Keep refusing every query string.** Rejected: YouTube channels, Google News searches and
  WordPress sites put the feed itself in the query, so the rule hid public feeds the rep asked for.
- **Allow named providers only.** Rejected: every self-hosted feed would need adding by hand.
