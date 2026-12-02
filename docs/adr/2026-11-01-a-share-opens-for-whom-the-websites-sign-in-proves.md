# A share opens for whom the website's sign-in proves

Status: accepted.

A file or Canvas is private until the user shares it from its Share button, with named people or
as a link that ends within 90 days. A share's address is `/shared/<profile>.<random>` at the
gateway, which forwards it to the profile it names without a token, as it does an admin link. A
link opens for anyone holding it until it ends. A share with named people opens only for them:
the gateway names the viewer in `x-atlas-viewer` by the email their sign-in at Atlas's website
proved (Google or Microsoft, as the website's own sign-in already checks), drops any copy of that
header a client sent, and sends on none of the viewer's own credentials. Revoking a share, or its
end, stops it at once: the profile checks it on every request. Atlas itself shares only on the
user's yes on its card, and that card is on the floor, so no level or rule lets it go without.

## Considered options

- **A secret link per person, no sign-in.** Simpler for the viewer. Rejected on 2026-10-31 by the
  user: whoever a link is forwarded to gets in.
- **Share through the user's Google Drive or OneDrive.** A Canvas isn't a Drive file, and a file
  the user keeps in Atlas would have to go to their drive first.

## Consequences

- Anyone who opens a share for named people signs in at the website, which gives them an Account
  with no Plan, as any first sign-in there does.
- A profile trusts `x-atlas-viewer` because only the gateway reaches its socket; on a developer's
  machine, where the engine listens on a port, the header proves nothing.
