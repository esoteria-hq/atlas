# Feeds use anonymous public sockets on the isolated computer

The refusal of every query string is superseded by
`docs/adr/2026-10-12-feed-addresses-keep-their-public-query-string.md`. The rest stands.

RSS/Atom retrieval uses the cloud computer's typed `/feeds/read` route. The engine stores a Profile-local feed identity and conditional validators and never opens its publisher URL. The ordinary computer broker applies runtime admission; task claims and lease fences precede the network request and are checked again before its result returns. This adds no shell command or second fetch service.

The reader allocates no browser and cannot access authenticated site state. A dedicated HTTPCore network backend resolves all destinations, refuses non-public addresses, and connects to the checked literal IP. TLS still verifies the original hostname. Every redirect gets the same checks on a fresh connection; no cookies, authorization, environment proxy, arbitrary query tokens or old-target validators are forwarded. This preserves the existing arbitrary-Server-fetch prohibition.

Requests allow three redirects and fifteen seconds in total. Both transfer and decoded XML are bounded to two MiB, with at most one hundred parsed entries. UTF-8 XML rejects DTD/entity declarations and XInclude; the parser never follows external resources. Entry links and enclosure/media markup remain inert untrusted evidence. Invalid or incomplete reads preserve the previous successful observation. Conditional validators are private to this Profile and do not enter chat.

HN and feed monitors use the existing durable observed/handled comparison flow. Baselines and unchanged reads finish quietly before model dispatch. Changed evidence is investigated under the accepted source, attention criteria, revision and allowance; ownership and compatible routine memory are checked before accepting progress.
