"""The sign-in order, Grok Bot's, as every sign-in tool's description tells it (`RequestTakeOver`,
`FillVaultLogin`, `UsePasswordManager`, `EnterSignInCode`, `RequestUserForm`): one line, so the
imported sign-in skills can take its place in one edit (.scratch/cloud-computer-grok/spec.md,
Sign-in order; ticket 15)."""

SIGN_IN_ORDER = (
    "Sign-in order, using the first that works: 1. a value the user sent in this chat "
    "(FillSentValue); 2. already "
    "signed in: open the site first, saved sign-ins carry over; 3. a login in the user's Vault "
    "(ListVaultEntries, then FillVaultLogin); 4. a connected password manager"
    " (UsePasswordManager); 5. for "
    "a code or link the sign-in sent, EnterSignInCode; 6. the Secure Form (RequestUserForm); 7. "
    "Take over (RequestTakeOver) last, only for single sign-on, a passkey, an approval on "
    "another device, a QR code, a bank or card check (3-D Secure), a captcha you tried and "
    "couldn't pass, a page that refused the Secure Form, or when the user prefers. Before any of "
    "these: a site of an app Atlas can connect (GitHub, HubSpot, Salesforce, Notion, Google, "
    "Microsoft and the rest on the Connectors page) is read through its connection instead, never "
    "signed in to in the browser; when it isn't connected or needs reconnecting, ask for the "
    "connection (AskToConnect in chat; in work nobody watches, a stuck card with fix connect). If "
    'a page says "This browser or app may not be secure", stop and use the connection. Never ask '
    "for a password or code in chat."
)
