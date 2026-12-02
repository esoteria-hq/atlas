# The gateway checks Plans, and a root builder makes profiles after payment

Atlas is now bought by the month, and an Account exists from its first sign-in, before anything
is paid. The check "may this Account use Atlas?" is the gateway's, on every relayed request, from
the Plan it holds in its Accounts store: the desktop app and the website hold no licence and can't
be patched past it, and a refused request gets 402 with the reason (no Plan, setting up, full,
Locked) so the app shows Start your plan instead of signing the person out. Building a profile
and its cloud computer needs root, which the gateway is deliberately denied, and costs money, so
the gateway only writes a job; `atlas-builder.service` (root, `profilectl work`) builds, locks,
unlocks and deletes, one job at a time, refunding a payment whose build fails. Stripe is the only
source of what's paid: its signed webhook to the gateway, re-read from Stripe's API, never trusted
from the app. This replaces invite-only access and `profilectl approve` (from
`docs/adr/2026-10-17-accounts-and-a-key-per-device.md`); Free plans given by `profilectl
free-plan` take their place for testers.

## Considered Options

- **A licence checked in the app** (a signed token the app verifies): a copy of the app could be
  patched past it, and the profile on the server would still run.
- **Building at sign-up**: every sign-up would cost a profile and a cloud computer whether or not
  it ever paid.
- **Letting the gateway build**: it would need root and the machine broker, undoing the reason
  it's the one sandboxed door from the Internet.
