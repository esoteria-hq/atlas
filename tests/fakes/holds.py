"""Points where a scripted reply's stream waits: a `Hold` until the test releases it, `Quiet` for
a stretch of real time; and which holds something waits at now (`held`), so a test can tell work
it keeps going from work due to call the model (`tests/fakes/runs_due.py`)."""

import asyncio
import threading
import time
from collections.abc import AsyncIterator
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any

from atlas.store import runs
from tests.waits import HANG_GUARD, HOLD_GIVES_UP


class Hold:
    """A point in a reply where the stream waits until the test releases it.

    Safe across threads: a test driving the engine from another thread (FastAPI's TestClient)
    can wait for the stream to arrive here and then release it.
    """

    def __init__(self) -> None:
        self._reached = threading.Event()
        self._released = False
        # When the test released it (`time.monotonic()`), None while it holds.
        self.released_at: float | None = None
        # Why the test must not wait here: the turn whose reply holds it came only by luck
        # (`tests/fakes/report_turns.py`).
        self.unowed: str | None = None
        # Why the work held here went on without the test's release: no one released it before
        # `HOLD_GIVES_UP`.
        self.gave_up: str | None = None
        self._lock = threading.Lock()
        self._waiters: list[tuple[asyncio.AbstractEventLoop, asyncio.Event]] = []

    def reached(self) -> bool:
        """Whether a stream has reached this hold."""
        return self._reached.is_set()

    def wait_reached(self) -> None:
        """Block until the stream reaches this hold; fail the test only after `HANG_GUARD`."""
        if not self._reached.wait(HANG_GUARD):
            raise AssertionError(f"the scripted reply did not reach its hold in {HANG_GUARD:.0f}s")
        if self.unowed is not None:
            raise AssertionError(self.unowed)

    def release(self) -> None:
        """Let the work held here go on; fails when it already went on after `HOLD_GIVES_UP`."""
        with self._lock:
            self._released = True
            self.released_at = time.monotonic()
            waiters = list(self._waiters)
            _PARKED.pop(self, None)
        for loop, event in waiters:
            loop.call_soon_threadsafe(event.set)
        if self.gave_up is not None:
            raise AssertionError(self.gave_up)

    async def reach(self, *, session: str | None = None) -> None:
        """Called by the stream or a fake: mark this hold reached, then wait until it is released.
        It holds the run of `session`, which a scripted reply's stream names; a fake's hold holds
        the run it is reached in (a tool step's), or else the task being prepared there. Past
        `HOLD_GIVES_UP` unreleased, it lets the work go on and the test's `release` fails."""
        if session is None:
            run = runs.current.get()
            session = run.session_id if run is not None else PREPARING.get()
        self._reached.set()
        event = asyncio.Event()
        with self._lock:
            if self._released:
                return
            self._waiters.append((asyncio.get_running_loop(), event))
            _PARKED[self] = session
        try:
            await asyncio.wait_for(event.wait(), HOLD_GIVES_UP)
        except TimeoutError:
            self.gave_up = f"nothing released the hold in {HOLD_GIVES_UP:.0f}s, so its work went on"
        finally:
            _PARKED.pop(self, None)


# The session of the task the engine is preparing (reading its source before its run starts) in
# this context; `runs_due` sets it as the engine prepares each.
PREPARING: ContextVar[str | None] = ContextVar("preparing", default=None)

# The holds something waits at now, unreleased: work the test itself keeps going. Each names the
# session whose run, or task being prepared, waits there; None for a hold reached outside both
# (a collector's, the upkeep's), which holds no task.
_PARKED: dict[Hold, str | None] = {}


def held() -> frozenset[str]:
    """The sessions whose run, or task being prepared, waits at a hold."""
    return frozenset(session for session in _PARKED.values() if session is not None)


def forget_parked() -> None:
    """Forget the holds left unreleased when a test ended, so the next test in the worker
    starts with none (the `fake_openai` fixture's teardown)."""
    _PARKED.clear()


@dataclass(frozen=True)
class Quiet:
    """`seconds` of real time in which the stream sends no event: nothing at all, or only the SSE
    comment `: keep-alive` every `keep_alive` seconds, as DeepSeek sends while a request waits."""

    seconds: float
    keep_alive: float | None = None

    async def lines(self) -> AsyncIterator[dict[str, Any]]:
        """The keep-alive comments, as `{"comment": ...}`, spread over the quiet time."""
        if self.keep_alive is None:
            await asyncio.sleep(self.seconds)
            return
        for _ in range(int(self.seconds / self.keep_alive)):
            await asyncio.sleep(self.keep_alive)
            yield {"comment": "keep-alive"}
