# Finance apps through MCP where reps can sign in themselves, the API elsewhere

Ramp, Brex, Mercury, Expensify and Navan connect through each one's hosted MCP server; Stripe,
Link, QuickBooks and Xero through their APIs. One route per provider. The deciding fact is who
may connect: a rep is rarely a finance admin. Brex's, Mercury's, Expensify's and Navan's servers
register each profile themselves (as Apollo's does) and act as the rep with the rep's own
permissions, while their APIs need an admin's token or a partner approval; Ramp's API needs an
admin and Ramp's SOC 2 partner review, its MCP only an allowlisted return address, and Ramp's
Agent Cards exist only through its MCP. Stripe's MCP offers one catch-all write tool an allow-list
can't narrow, Link has no MCP, and QuickBooks and Xero have no hosted server we could verify.

What each MCP route lacks is mostly what the rep ruled out (moving money, admin work). The one
real gap is a Ramp receipt upload, which its MCP can't take; Ramp's API joins for that alone if
Ramp approves Esoteria as a partner.

Stripe and QuickBooks need an admin to connect. The rep can send their finance admin a link from
Atlas: opening it starts a fresh sign-in for that rep's profile, and the connection lands there
alone. Stripe also takes a restricted, agent-tagged key the admin makes and the rep pastes.

## Considered options

- **Every provider through its API.** Full control and events, but most reps couldn't connect
  anything without their admin, and Ramp, Brex, Mercury and Intuit each gate production behind a
  partner review.
- **Both routes for each provider.** Twice the work, and the API half brings back the admin and
  partner walls MCP avoids.
- **A connection platform (Composio, Pipedream).** Rejected for every provider in
  `docs/adr/2026-10-09-google-and-microsoft-through-their-own-apis.md`.

## Consequences

- Every finance provider has a switch in the profile's config: Brex, Mercury, Expensify and Navan
  start on; Stripe, Link, Ramp, QuickBooks and Xero start off until Esoteria's app or approval with
  each is in place, or for a test profile on a provider's sandbox before then.
- The admin's link is a second path the gateway forwards without a rep token, as it does sign-in
  returns (`docs/adr/2026-10-09-the-gateway-forwards-sign-in-returns.md`): one use, seven days.
- No finance events yet: Atlas reads when asked. Stripe and Ramp webhooks wait for proactivity.
