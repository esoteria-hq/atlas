# The gateway publishes Atlas's client description, for the host Caddy names

Affinity's sign-in server registers no clients: it takes a client id that is the https address of
a JSON description of the client (a client ID metadata document,
draft-ietf-oauth-client-id-metadata-document, which the MCP authorization spec recommends), fetches
it, and accepts only the return addresses it names. So Esoteria publishes one description of Atlas,
and the gateway serves it at `GET /oauth/client.json` without a token, answering it itself so it
reaches no profile. It names `<public address>/oauth/callback`, the return address every profile on
the server already names, so one description serves every profile and the gateway's existing
forwarding of sign-in returns routes each back by its state. The public address is the host and
scheme Caddy names in `X-Forwarded-Host` and `X-Forwarded-Proto`, read by the same function
(`atlas.sign_in_return.public_url`) the engine uses to make its return address, so the
description's address (the client id a profile sends), the return address it names and the one a
profile sends agree by construction, with nothing to configure.

MCP sign-in keeps dynamic registration wherever a sign-in server offers it, and uses the
description only where a server offers no registration but says it reads descriptions
(`client_id_metadata_document_supported`), so every app that signed in before signs in as before.

## Considered options

- **The address from `/etc/atlas/server-url`.** Rejected: the gateway would read a file only
  provisioning writes, and a profile's return address would still come from Caddy's header, so
  the two could disagree on a server reached under another name.
- **Each profile serving its own description.** Rejected: it would need a token-free path into
  every profile, and a description per profile names the same return address anyway.
- **Descriptions before registration wherever a server reads both**, as the MCP spec's priority
  order says. Rejected for now: every app that registers today (TheirStack's server reads both)
  would change how it signs in, untested against a real account; registration is kept where it
  works, and an app can move once a live sign-in shows its registration refused.

## Consequences

- The gateway has a second token-free path. It reveals nothing about profiles, and its answer is
  the same for every caller on the same host.
- An engine reached without the gateway (development, an http return address) can't sign in to an
  app that takes only a description; it says so before the app's page opens.
