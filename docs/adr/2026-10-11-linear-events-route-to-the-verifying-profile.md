# Linear events route to the profile that verifies them

Status: accepted; API/REST and event implementation delivered, live setup pending.

The first Linear event integration uses an admin-managed team-scoped webhook per profile and
organization binding. An opaque registered callback route lets the gateway relay bounded raw
requests to that profile, where signature, freshness, organization, binding and accepted routine
are checked before durable event receipt. The route permits delivery only: it grants no action
authority, and the gateway neither reads profile data nor holds provider access tokens.

This adds a provider-event exception alongside the existing OAuth-return exception in
`docs/adr/2026-10-09-the-gateway-forwards-sign-in-returns.md`; every ordinary API path still
requires its bearer token. Application-level fan-out across profiles is deferred: it would
require a new shared authorization/routing service. Per-binding webhook setup costs an admin
step but keeps provider verification and routine authority inside each isolated profile without
requesting admin OAuth scope for ordinary issue work. Inactive bindings remain inert even if
an upstream webhook has not yet been removed.

The event ticket must update gateway documentation, contracts, conformance and any affected
import rule in the same implementation change. The gateway now implements registered Linear event POST routing alongside OAuth returns.
Deployment and real webhook acceptance remain operational gates.
