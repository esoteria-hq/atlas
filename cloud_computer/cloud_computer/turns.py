"""Whose turn it is on the browser: one of Atlas's sessions holds it at a time.

A session that asks while another holds it waits, at most `wait_at_most` seconds per request,
then is told to ask again; its place in line is kept between asks. When the holder lets go, a
waiting chat run goes ahead of any waiting job or event run, and runs of a kind go in the order
they first asked. A holder that hasn't asked for `quiet_after` seconds lets go by itself, so an
engine that died mid-run can't keep the browser.
"""

import asyncio
import contextlib
import time
from collections.abc import Callable
from dataclasses import dataclass


class NotYourTurn(Exception):
    """Another session holds the browser and didn't let go in time; ask again."""


@dataclass
class _Waiter:
    trigger: str
    first_asked: float
    last_asked: float


class Turns:
    def __init__(
        self,
        *,
        wait_at_most: float = 20.0,
        quiet_after: float = 120.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._wait_at_most = wait_at_most
        self._quiet_after = quiet_after
        self._clock = clock
        self._holder: str | None = None
        self._holder_asked = 0.0
        # The run that last took the browser, until it lets go: one gone quiet still is.
        self._run: str | None = None
        self._waiting: dict[str, _Waiter] = {}
        self._changed = asyncio.Condition()

    async def take(self, session_id: str, trigger: str, *, run: bool = True) -> None:
        """Return once `session_id` holds the browser; NotYourTurn after waiting too long. A turn
        that isn't a run's (the user's yes to a parked send) leaves the run that last took the
        browser as it was, so that run's next request carries on, not begins (`starts_run`)."""
        async with self._changed:
            now = self._clock()
            waiter = self._waiting.setdefault(session_id, _Waiter(trigger, now, now))
            waiter.last_asked = now
            deadline = now + self._wait_at_most
            # Woken when someone lets go, and every second besides, to see a holder gone quiet.
            while not self._may_take(session_id):
                remaining = deadline - self._clock()
                if remaining <= 0:
                    raise NotYourTurn
                with contextlib.suppress(TimeoutError):
                    await asyncio.wait_for(self._changed.wait(), min(remaining, 1.0))
            del self._waiting[session_id]
            self._holder, self._holder_asked = session_id, self._clock()
            if run:
                self._run = session_id

    async def release(self, session_id: str) -> None:
        """`session_id` is done with the browser (its run ended); the next in line may take it."""
        async with self._changed:
            self._waiting.pop(session_id, None)
            if self._holder == session_id:
                self._holder = None
            if self._run == session_id:
                self._run = None
            self._changed.notify_all()

    def held(self) -> bool:
        """Whether a session holds the browser now (one gone quiet doesn't)."""
        self._let_go_of_quiet_holder()
        return self._holder is not None

    def starts_run(self, session_id: str | None) -> bool:
        """Whether a request of `session_id` begins a run on the browser: it isn't the run that
        last took it and hasn't let go, however long that run has been quiet (thinking for
        minutes between two steps). A request of no run (the Screen's) begins none."""
        return session_id is not None and session_id != self._run

    def run_going(self) -> bool:
        """Whether a run took the browser and hasn't let go, however long it has been quiet."""
        return self._run is not None

    def _let_go_of_quiet_holder(self) -> None:
        if self._holder is not None and self._clock() - self._holder_asked > self._quiet_after:
            self._holder = None

    def _may_take(self, session_id: str) -> bool:
        now = self._clock()
        self._let_go_of_quiet_holder()
        if self._holder == session_id:
            return True
        if self._holder is not None:
            return False
        # Someone who stopped asking (its run gave up waiting) holds no place in line.
        stale = [
            other
            for other, waiter in self._waiting.items()
            if other != session_id and now - waiter.last_asked > 2 * self._wait_at_most
        ]
        for other in stale:
            del self._waiting[other]
        return min(self._waiting, key=lambda other: self._place(other)) == session_id

    def _place(self, session_id: str) -> tuple[bool, float]:
        waiter = self._waiting[session_id]
        return (waiter.trigger != "chat", waiter.first_asked)
