# Ending the engine's token closes the sockets it opened

Status: accepted (2026-12-07).

On an engine no gateway fronts, Sign out (`POST /account/sign-out`, `atlas/api/auth.py`) deletes
the profile's token hash. The token check runs only when a request or socket arrives, so a socket
already open kept working: a chat it sent after the token ended was stored. Every computer
`atlas connect` set up shares that one token, so the user signing out expects all of them to stop
at once.

**The token check keeps the sockets it let in.** `RequireProfileToken` hands each WebSocket it
accepts to `OpenSockets`, which wraps that socket's receive and send. Ending the token closes each
one with 1008 (policy violation) and drops anything it would still send; the client's answer to
the close, or any message it sends first, ends the socket unread. Receiving stays a plain await:
racing each receive against the token ending put two tasks and a turn of the event loop before
every message, and the chat socket's answers then went out of order under load. The client dials
again and is refused (401), and the desktop shows Signed out. Only sockets carry the token past the
check: shares, admin links and providers' event deliveries are plain web requests that check
themselves.

The desktop lets only a 401 (the key refused) outweigh a socket that still looks open. A 403 or the
gateway's wrong-token 429 can answer while the key still works, so it signs out only a computer
with no socket open.

A Device's line closed this way is signed out like one the gateway ends: its Mac route switch is
kept as off until its next hello says it again.

`atlas setup` replacing the token runs in its own process and closes nothing: an app on the old
token keeps its open sockets until they drop, and is refused when it dials again. Its words say
so; closing those sockets from setup is left for later.

One task per socket starts with no owner (`scripts/check_background_tasks.py`'s `EXCEPTIONS`): the
close a socket gets when its token ends, cancelled when the socket's app returns, so it ends with
its socket.

A profile the gateway serves has nothing of its own to end: it answers `signed_out: 0`, so a
computer on a shared key that reaches it isn't told its Sign out failed.
