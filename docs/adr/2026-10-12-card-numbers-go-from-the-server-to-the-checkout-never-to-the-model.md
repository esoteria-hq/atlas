# Card numbers go from the server to the checkout, never to the model

To pay, Atlas gets a one-time card (Link's, once the rep allows the purchase) or a Ramp Agent
Card's details (the result of one Ramp MCP tool). The engine takes them on the server, keeps them
in memory only, and hands them to the cloud computer service, which types them into the checkout's
card fields itself; the model is told only "card ending 1234 filled". The integration catches
Ramp's tool result before it becomes a tool output. No database row, log, card payload,
screenshot or model message holds a number, and the cloud computer drops it once the fields are
filled.

This narrows `docs/adr/2026-10-10-each-rep-has-a-cloud-computer-that-holds-no-tokens.md`: a
one-time card passes through the cloud computer for the moment it takes to fill, as a typed
password would under Take over. It is single-use and capped at the purchase's amount, so a leak
is worth one purchase at most.

## Considered options

- **Take over for every checkout.** The rep types their own card. Safe, but it makes the rep
  sit through every purchase, which is what an agent wallet exists to avoid. It stays the
  fallback when the service can't find the card fields.
- **The model types the number like any other field.** Rejected: it would sit in model history
  and in the provider's logs.
