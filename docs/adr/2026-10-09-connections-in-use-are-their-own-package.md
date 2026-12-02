# Connections in use are their own package

`atlas.connections` pairs each of the rep's connections with its provider's client and makes calls
with a fresh token: refreshed when it is about to expire, retried once after the provider refuses
it, and the connection marked for reconnecting when the sign-in can't be refreshed. Tools read
through it and approvals send through it, so it can sit in neither: approvals may not import
tools, and tools may not execute what the rep approved. It sits above `atlas.integrations` (leaf
HTTP clients, which may not touch the database) and `atlas.store` (rows), and its own import rule
keeps the harness, tools and approvals out of it.
