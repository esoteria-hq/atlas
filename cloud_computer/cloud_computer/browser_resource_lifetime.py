"""Interrupt owned resource reads promptly when task or human-control authority changes."""

import asyncio
from collections.abc import Awaitable, Callable

from cloud_computer.async_cleanup import finish_cleanup


async def owned_read[T](work: Awaitable[T], validate: Callable[[], None]) -> T:
    """Poll authority, cancelling and joining work on exit; the caller bounds total duration."""
    pending = asyncio.ensure_future(work)
    try:
        validate()
        while True:
            ready, _ = await asyncio.wait([pending], timeout=0.1)
            validate()
            if ready:
                return await pending
    finally:
        if not pending.done():
            pending.cancel()
        await finish_cleanup(asyncio.gather(pending, return_exceptions=True))
