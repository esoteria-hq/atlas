"""Two mends to httpcore 1.0.9's connection pool, so no httpx client in the engine loses a
connection to a request cut off mid-flight (a deadline around a call, a user's Stop, a run's time
limit; ESO-419, docs/adr/2026-11-25-the-engine-mends-httpcores-pool-for-cut-off-requests.md).

1. httpcore's asyncio locks take a free slot without yielding, as httpcore2 (the OpenAI SDK's copy)
   takes them. httpcore 1.0.9's lock yields once on the way in, even when free, and a cut-off
   landing there skips the code that keeps the pool's books: as a new connection's first request
   starts, the connection stays new for good; as a response closes, it stays in use for good.
2. A connection no request holds is given back: the pool closes it unless it is idle. httpcore
   opens a connection for a request and hands it over, and a request cut off before it uses it
   (queued behind a full pool and woken as a slot frees, or while it closes an expired connection
   on its way in) leaves the pool with that connection opening for good.

Once every connection in a pool is stuck, each later request waits out its pool timeout. Nothing
else changes: a request cut off before it is sent is still never sent.

The mends reach into httpcore's private names, so they hold for 1.0.9 alone: `pyproject.toml` pins
it, and any other version stops the engine at import until they are checked against it (or
removed, once httpcore gives a cut-off request's connection back itself)."""

import anyio
import httpcore
from httpcore import _synchronization
from httpcore._async.connection_pool import AsyncConnectionPool
from httpcore._async.interfaces import AsyncConnectionInterface

MENDED_VERSION = "1.0.9"

if httpcore.__version__ != MENDED_VERSION:
    raise ImportError(
        f"atlas/http_pools.py mends httpcore {MENDED_VERSION}'s private pool, but httpcore "
        f"{httpcore.__version__} is installed: check the mends against it, or drop them if it "
        "gives a cut-off request's connection back itself."
    )

_lock_made = _synchronization.AsyncLock.setup
_semaphore_made = _synchronization.AsyncSemaphore.setup
_assigned = AsyncConnectionPool._assign_requests_to_connections  # pyright: ignore[reportPrivateUsage] - the one place the pool hands out connections


class _FreeLock(_synchronization.AsyncLock):
    def setup(self) -> None:
        _lock_made(self)
        if self._backend == "asyncio":
            self._anyio_lock = anyio.Lock(fast_acquire=True)


class _FreeSemaphore(_synchronization.AsyncSemaphore):
    def setup(self) -> None:
        _semaphore_made(self)
        if self._backend == "asyncio":
            self._anyio_semaphore = anyio.Semaphore(
                initial_value=self._bound, max_value=self._bound, fast_acquire=True
            )


def _assigned_after_giving_back(pool: AsyncConnectionPool) -> list[AsyncConnectionInterface]:
    """httpcore's assignment of requests to connections, after taking out of the pool every
    connection that no request holds and that isn't idle or closed: one a request was handed and
    was cut off before it used. They join the pool's list to close, as its expired ones do."""
    held = {id(request.connection) for request in pool._requests}  # pyright: ignore[reportPrivateUsage] - every request in the pool, sent or waiting
    unheld = [
        connection
        for connection in pool._connections  # pyright: ignore[reportPrivateUsage] - the pool's connections
        if id(connection) not in held and not (connection.is_idle() or connection.is_closed())
    ]
    for connection in unheld:
        pool._connections.remove(connection)  # pyright: ignore[reportPrivateUsage] - taken out, as httpcore takes out an expired one
    return unheld + _assigned(pool)


def mend_http_pools() -> None:
    """Apply both mends wherever httpcore makes a lock or a pool. Running it again changes
    nothing."""
    _synchronization.AsyncLock.setup = _FreeLock.setup  # pyright: ignore[reportAttributeAccessIssue] - httpcore makes its locks inside its pool and connections, so the class is the one place to reach them
    _synchronization.AsyncSemaphore.setup = _FreeSemaphore.setup  # pyright: ignore[reportAttributeAccessIssue] - as the lock's
    AsyncConnectionPool._assign_requests_to_connections = _assigned_after_giving_back  # pyright: ignore[reportPrivateUsage,reportAttributeAccessIssue] - every pool runs it after a request comes or goes
