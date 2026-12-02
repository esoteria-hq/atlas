# The route broker routes notices by verified accounts

Apps tell Atlas of a change the moment it happens (Atlas also does rounds since `2026-10-19-atlas-does-rounds-not-routines.md`, but notices stay its only instant source), so
every rep's notices must reach their profile without an admin registering routes by hand. A root
route broker (`atlas routes`) does it when a rep connects: on its socket the kernel names the
asking profile, which may route only its own random routes (a Google channel, a Graph
subscription) and, behind a shared door (one Pub/Sub push for Gmail, the Slack app's one Events
URL, Linear's app webhook), only an account the vendor confirms is its own when the broker shows
it the profile's sign-in. An account another profile holds stays theirs.

This replaces "a payload never selects its profile"
(`docs/adr/2026-10-15-source-callbacks-use-fixed-profile-routing.md`,
`docs/adr/2026-10-11-linear-events-route-to-the-verifying-profile.md`) for the shared doors: the
gateway reads the mailbox or organization a notice names and sends it to the profile the broker
verified for it, at that profile's own route. The gateway still checks nothing there; each profile
verifies what reaches it (the Pub/Sub token, Linear's signature), so a forged notice reaches only
an account's verified owner and is refused there.

## Considered options

- An admin's profilectl per rep (as before): no rep gets instant notices until someone remembers.
- Profiles writing the registry themselves: one compromised profile could claim another rep's
  mailbox or channels and read their notices.
- A Pub/Sub subscription per rep: needs Google Cloud admin keys on the server, and every
  subscription on the topic receives every rep's notices anyway.

## Consequences

The broker holds a rep's sign-in only for the vendor's one "who am I" call and keeps nothing. It
writes `/etc/atlas` (its unit's one write path) under profilectl's lock, and needs the network to
ask vendors, never the metadata service.
