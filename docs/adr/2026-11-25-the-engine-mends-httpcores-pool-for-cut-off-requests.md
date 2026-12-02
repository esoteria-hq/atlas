# The engine mends httpcore's pool for cut-off requests

Status: accepted (Vivek, 2026-11-25).

Atlas cuts requests off mid-flight all the time: a deadline around a call, the user's Stop, a run's
time limit. httpcore 1.0.9, the pool under every httpx client in the engine, loses a connection to
some of those cut-offs and never gets it back. Once every connection in a pool is lost, each later
request on that client waits out its pool timeout; ESO-384's Google calls failed that way for days
(Linear ESO-419). httpcore loses a connection in two ways:

- Its asyncio lock yields to the event loop on the way in, even when free, and a cut-off landing
  there skips the code that keeps the pool's books: a new connection stays new for good, or a
  closing response leaves its connection in use for good.
- It opens a connection for a request and hands it over before the request runs; a request cut
  off in between (queued behind a full pool and woken as a slot frees, or while it closes an
  expired connection on its way in) leaves that connection opening for good.

So the engine mends httpcore at its source, process-wide, when `atlas` is imported
(`atlas/http_pools.py`): its asyncio locks take a free slot without yielding, as httpcore2 (the
OpenAI SDK's copy) already does, and the pool closes any connection no request holds unless it is
idle. A request cut off before it is sent is still never sent.

What it touches is private to httpcore: `_synchronization.AsyncLock.setup` and
`AsyncSemaphore.setup`, `AsyncConnectionPool._assign_requests_to_connections`, and the pool's
`_requests` and `_connections`. It is guarded three ways:

- `pyproject.toml` pins httpcore to exactly 1.0.9.
- Importing `atlas` raises when any other httpcore version is installed, so an upgrade stops the
  engine at start instead of undoing the mends quietly.
- `tests/integrations/test_providers_cut_off.py` cuts requests off at each place a connection was
  lost and checks that a fresh call still goes through and that no cut-off write was sent.

Remove the mends when httpcore gives a cut-off request's connection back itself, or when the
engine's clients move to httpcore2: run the tests without them first, and drop the pin with them.

The deadlines around calls (`_isolated`'s 30 seconds, `page_changes`' wait) stay: with the pool
mended they no longer cost a connection.

## Considered Options

- Close each response in a task of its own, or carry a cut-off request on to its answer: either
  kept the connection, but carrying it on sent a write the caller had stopped (an email, a CRM
  write, a purchase), which changes what a user's Stop means.
- Drop the outside deadlines and rely on httpx's own timeouts: a Stop and a run's limit still cut
  requests off, so the pool would still lose connections.
- Move every client to httpx2 and httpcore2 now: a larger change across every integration, left
  for its own issue.
- Wait for an httpcore release with the fix: none is out, and the failure is in production now.
