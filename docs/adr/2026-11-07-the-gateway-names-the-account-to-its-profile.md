# The gateway names the Account to its profile

Atlas names the user in every prompt ("Your user is …") and in Account, and signs drafts with
that name. Until now the only source was the name the user typed in Settings › Account
(`rep_name` in `config.yaml`). The connected mailbox's account name was dropped as a source
earlier today, because the user never chose it. With no typed name, Atlas had no name at all,
although the user signed in to Atlas with Google or Microsoft and the gateway keeps that
Account's `name` (`atlas/gateway/accounts.py`, `record_sign_in`). The engine never received it.

Grok Bot names the user from the account they signed in to it with. The full name is sent with
each request and read when the prompt is built
(`deps.requestContext.resolve().userFullName`,
`~/code/grok-re/system-prompt/source-ce1748b/grok-bot-harness/src/runner/system-prompt-assembly.ts:641-645`),
and the line is left out when there is none (`prompt-sections/user-identity-prompt.ts:4`).

Atlas now does the same through the headers the gateway already owns:

- **The gateway names the Account on each request it forwards with the profile's token.**
  Beside `x-atlas-device` and `x-atlas-device-kind` it sets `x-atlas-account-name`, the
  Account's name percent-encoded so any character survives a header
  (`atlas.bearer.account_name_header`, `atlas.gateway.credentials.on_behalf`). It sends it for a
  Device's key and for the shared key of a profile that has an Account, and on a socket's
  handshake too (`relay._HANDSHAKE`). Like the Device's headers, the gateway alone sets it: any
  copy a client sent is dropped on the way in (`credentials._NAMING`). An Account without a name
  sends none.
- **The engine keeps the latest as the sign-in name.** A middleware
  (`atlas/api/sign_in_name.py`) reads the header on any request that carries the profile's
  token, and writes it to a single-row table, `sign_in_name` (`atlas/store/sign_in_name.py`),
  only when it differs from the last one kept. A request that arrives without the token (a
  sign-in's return, an admin link, a share, an event delivery) names no one. The name is stored
  rather than read per request because proactive work, a Wake-up or a routine, builds its
  prompt with no request in hand.
- **`users_name` is the typed name, else the sign-in name, else None.** A desktop with a local
  engine and no gateway has no sign-in name, so it has none until the user types one.
  Forget everything keeps the sign-in name: it is the user's sign-in, not something Atlas
  learned, and the gateway would name it again on its next request.

The wire contract is unchanged. This is a header between the gateway and its profile, like
`x-atlas-device`, not a request or event the desktop sends. No boundary moves.

## Considered Options

- **The gateway hands the name over once, at sign-in or when it builds the profile.** That needs
  a new gateway-to-profile call, and a retry for a profile that is stopped at that moment. A
  header on requests the gateway already forwards needs neither, and it corrects itself on the
  next request.
- **Writing the sign-in name into `config.yaml`.** That file holds what the user and developer
  set (behaviour). The sign-in name is a fact the gateway reports, and `users_name` already reads
  the profile database.
- **Reading the header only when the chat socket opens.** Smaller, but the desktop's device
  line and HTTP calls would not count, so a user who never opens the window would stay unnamed.
