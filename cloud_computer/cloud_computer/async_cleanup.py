"""Finish owned resource teardown through repeated caller cancellation."""

import asyncio
from collections.abc import Awaitable


async def finish_cleanup(work: Awaitable[object]) -> None:
    """Drain caller-bounded cleanup despite cancellation, then propagate failure or cancellation.

    Adds no deadline; a cleanup failure takes precedence over deferred cancellation.
    """
    cleaning = asyncio.ensure_future(work)
    cancelled = False
    while not cleaning.done():
        try:
            await asyncio.shield(cleaning)
        except asyncio.CancelledError:
            cancelled = True
    cleaning.result()
    if cancelled:
        raise asyncio.CancelledError
