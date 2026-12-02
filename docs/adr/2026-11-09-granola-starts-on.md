# Granola starts on

Granola's hosted MCP connection is on for every user, so it connects from Connectors with no admin
step. An admin can still switch it off (`hosted_mcp: disabled: [granola]` in the profile's
`config.yaml`), and every other hosted preset, Gong among them, still waits for
`hosted_mcp: enabled:`. Many sales users keep their call notes in Granola; with it off, a write-up
of a meeting Atlas didn't record had only Meet or Teams transcripts and emailed recaps to go on.

The terms check, read 2026-11-09:

- Granola's MCP server (`https://mcp.granola.ai/mcp`) signs each user in with OAuth and registers
  clients itself (Dynamic Client Registration), with no client ID, secret, partner registration
  or allowlist (https://docs.granola.ai/help-center/sharing/integrations/mcp). Its sign-in
  server's metadata (`https://mcp-auth.granola.ai/.well-known/oauth-authorization-server`) names a
  registration endpoint and takes public clients, so an engine registers its own client at its
  own return address and needs none of the deployed client-description set-up the catalog spec
  mentions for servers that only read descriptions.
- Granola's Platform Terms (19 December 2025) have no clause asking for Granola's written consent,
  unlike Fireflies' (2026-09-28, §6(a)), which keeps Atlas's Fireflies connector off.
- Their §3.6 asks that data downloaded from Granola be deleted when Granola gives notice. Nothing
  does that by itself: such a notice means switching Granola off and deleting what Atlas kept
  from it by hand. Granola's text can land in the chat history and its tool results, the
  follow-up drafts made from it, the write-ups and other Documents written from it, the Open
  items and Rolodex pages a write-up updates, and the Traces copied to Esoteria's Langfuse.
  Nothing marks any of these as coming from Granola today, so that deletion would be a search by
  hand through each. Making it workable (marking what came from Granola where it is kept, and a
  way to find and delete it) is a follow-up.
- A free Basic account gets no transcripts through it; a Business account does.

How Granola lists the meetings it has notes of, read 2026-11-09 with no Granola account to call it
(`atlas.api.meeting_notes` reads both shapes, and the catalog row names both tools):

- Granola's MCP page names `list_meetings` ("meeting ID, title, date, and attendees") and gives no
  answer shape. Clients that call it parse XML-like text: `<meetings_data from=… to=… count=…>`,
  then `<meeting id=… title=… date="Jul 8, 2026 5:30 PM GMT+2">` with
  `<known_participants>Name (note creator) from Company <address>, …</known_participants>`
  (paradigmxyz/centaur `crates/centaur-company-context/src/granola.rs`, 2026-10-21;
  plastic-labs/honcho `examples/granola/honcho_granola.py`, 2026-03).
- Another client's live check on 2026-11-05 found `search_meetings` (`from_date`, `to_date`,
  optional `limit`, `keywords`, `max_participants`) in place of `list_meetings`, each meeting
  carrying `meeting_at` with its UTC offset (nachogl1/maestro issue 522). Atlas asks
  `search_meetings` first when the connection lists it.

Gong stays off. Connecting it needs the customer's Gong tech admin to create an MCP integration
naming Atlas's callback, a paid seat and Gong credits, and Gong's developer terms bar competing
products, which needs a legal read first.

This changes "all new presets start switched off" (docs/specs/2026-10-26-hosted-mcp-catalog.md,
Deployment and permissions) for Granola only, as docs/adr/2026-11-07-hacker-news-starts-on.md
did for one public source.
