# Accounts sign in with Google or Microsoft, and each Device holds its own key

A rep now reaches Atlas from a website as well as the desktop app, and a website can't be set up by
pasting a shell command that writes `client.json`, nor hold one key that never expires. So each rep
has an Account: their work email, signed in with Google or Microsoft (asking only who they are,
separate from connecting Gmail or Outlook), owning exactly one profile. Every sign-in, browser or
desktop app, makes a Device with its own key, which the gateway maps to the profile as it maps the
profile's token today. The gateway owns Accounts and Devices; the profile's own token becomes a
secret only the gateway holds, presented on the Device's behalf with the Device's id, so the
engine's own check is unchanged and never sees a Device key. A Device is signed out on its own; a website key ends after 30 days unused
and 90 days at most, used or not, as OWASP asks of a browser session; a desktop key, on the rep's
own computer, only when the rep signs it out. The desktop app signs in the same way, through the rep's
browser, and the one shared key per profile is retired once every existing rep has signed in.
Signing in is the gateway's own (`atlas.gateway.sign_in`), so the gateway now reaches the
Internet, only Google and Microsoft in practice and never the metadata service or the private
network, where before it had no network at all. Access stays invite-only: an admin approves a request, which creates the profile and the Account,
and Atlas emails the person that they're in.

## Considered Options

- **An emailed one-time code**: needs Atlas to send sign-in mail and gives nothing Google and
  Microsoft don't; kept for later only if a rep has neither.
- **Pairing from the desktop app**: leaves out reps who never install it.
- **Keeping one key per profile**: signing out a forgotten browser would sign out every computer.

Invite-only access and approving by hand were later replaced by Plans and a builder:
`docs/adr/2026-10-17-the-gateway-checks-plans-and-a-builder-makes-profiles.md`.
