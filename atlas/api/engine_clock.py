"""The engine's clock as a waiting loop reads it: a wait looks at the clock again every so often
instead of sleeping the whole span, so a clock a test moves by hand (from another thread than the
loop's) ends it too. The engine's jobs wait on it; the approval desk's waits can share it."""

import asyncio
from collections.abc import Callable
from datetime import datetime

# How often a wait looks at the clock again, in seconds.
GLANCE = 1.0


async def sleep_until(
    clock: Callable[[], datetime], moment: datetime, *, glance: float = GLANCE
) -> None:
    """Wait until `clock` reads `moment` or later."""
    while (left := (moment - clock()).total_seconds()) > 0:  # noqa: ASYNC110 - polled: a test moves its clock from another thread than the loop's
        await asyncio.sleep(min(left, glance))


class EngineClock:
    """`clock` as a `Worker` reads it (`atlas.proactive.worker.Clock`), its waits looking at it
    again every `glance` seconds."""

    def __init__(self, clock: Callable[[], datetime], *, glance: float = GLANCE) -> None:
        self._clock = clock
        self._glance = glance

    def __call__(self) -> datetime:
        return self._clock()

    async def sleep_until(self, moment: datetime) -> None:
        await sleep_until(self._clock, moment, glance=self._glance)
