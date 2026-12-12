"""MovableClock: the time the engine sees, which a test moves between runs; the worker's waits end
when it is moved past them."""

import asyncio
from collections.abc import Callable
from datetime import UTC, datetime, timedelta


class MovableClock:
    """The time the engine sees; a test moves it between runs (`clock.now = ...`).

    Also the worker's clock: `await clock.sleep_until(moment)` ends once the clock is moved to or
    past `moment`, never by itself, so nothing really waits.
    """

    def __init__(self, now: datetime) -> None:
        self._now = now
        self._sleepers: list[tuple[datetime, asyncio.Future[None]]] = []
        self._listeners: list[Callable[[], None]] = []

    def subscribe(self, on_move: Callable[[], None]) -> Callable[[], None]:
        """Call `on_move` whenever `now` is assigned; returns an unsubscribe callable."""
        self._listeners.append(on_move)

        def unsubscribe() -> None:
            if on_move in self._listeners:
                self._listeners.remove(on_move)

        return unsubscribe

    @property
    def now(self) -> datetime:
        return self._now

    @now.setter
    def now(self, moment: datetime) -> None:
        self._now = moment
        for wake_at, woken in self._sleepers:
            if wake_at <= moment and not woken.done():
                woken.set_result(None)
        self._sleepers = [(at, woken) for at, woken in self._sleepers if not woken.done()]
        for listener in list(self._listeners):
            listener()

    def __call__(self) -> datetime:
        return self._now

    async def sleep_until(self, moment: datetime) -> None:
        if moment <= self._now:
            return
        woken = asyncio.get_running_loop().create_future()
        self._sleepers.append((moment, woken))
        await woken

    def since(self, days: float = 1) -> str:
        """`--since` for the trace commands, `days` before this clock, as a UTC time, since a
        relative window counts back from the real time."""
        return (self._now - timedelta(days=days)).astimezone(UTC).strftime("%Y-%m-%dT%H:%M")
