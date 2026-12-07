# Ending the engine's token closes the sockets it opened

Status: accepted (2026-12-07).

On an engine no gateway fronts, Sign out (`POST /account/sign-out`, `atlas/api/auth.py`) deletes
the profile's token hash. The token check runs only when a request or socket arrives, so a socket
already open kept working: a chat it sent after the token ended was stored. Every computer
`atlas connect` set up shares that one token, so the user signing out expects all of them to stop
at once.

**The token check keeps the sockets it let in.** `RequireProfileToken` hands each WebSocket it
accepts to `OpenSockets`, which wraps that socket's receive and send. Ending the token closes each
one with 1008 (policy violation), turns its next receive into a disconnect and drops anything it
would still send. The client dials again and is refused (401), and the desktop shows Signed out.
A socket a share, an admin link or a provider's event delivery opened never carried the token and
stays outside it.

Two tasks per socket start with no owner (`scripts/check_background_tasks.py`'s `EXCEPTIONS`): a
race between the next message and the token ending, which the socket's receive awaits, and the
close a socket gets when its token ends, cancelled when the socket's app returns. Both end with
their socket.

A profile the gateway serves has nothing of its own to end: it answers `signed_out: 0`, so a
computer on a shared key that reaches it isn't told its Sign out failed.
