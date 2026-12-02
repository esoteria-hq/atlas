"""Scripted fake of the server's machine broker, as the engine's cloud computer client asks it
to wake the profile's cloud computer.

    broker.answers(Waking("starting"), Waking("starting"))   # then ready, as it woke
    broker.wakes                                             # how often it was asked
    broker.reasons                                           # why, each time ("" for a step)
    broker.state = Waking("sleeping")                        # what a status read answers
    broker.meter = UsageUnavailable("unavailable")           # what a usage read answers
    broker.breaks = True                                     # each wake raises, as a bug would
    broker.decides(Waking("sleeping"))                       # the broker's own idle sleep

Each wake answers the next scripted answer, and ready once they run out; a status read answers
`state` (ready) and never wakes it; a follow waits for the next stage the broker `decides`.
"""

import asyncio

from atlas.integrations.machine_broker import ComputerUsage, Decided, UsageUnavailable, Waking


class FakeMachineBroker:
    def __init__(self) -> None:
        self.wakes = 0
        self.reasons: list[str] = []
        self.breaks = False
        self.meter: ComputerUsage | UsageUnavailable = ComputerUsage(
            "local-test-computer", 0, 0, True
        )
        self._answers: list[Waking] = []
        self.state = Waking("ready")
        self._decided: asyncio.Queue[Waking] = asyncio.Queue()
        # The stamp each follow named, oldest first.
        self.seen: list[str] = []
        # The engine's loop, once it follows: a test's thread decides through it.
        self._following: asyncio.AbstractEventLoop | None = None

    def answers(self, *answers: Waking) -> None:
        """How the next wakes answer, in order; ready after them."""
        self._answers.extend(answers)

    def decides(self, waking: Waking) -> None:
        """The broker decides `waking` itself (its idle sleep): the engine following hears it,
        from any thread."""
        if self._following is None:
            self._decided.put_nowait(waking)
        else:
            self._following.call_soon_threadsafe(self._decided.put_nowait, waking)

    async def follow(self, seen: str) -> Decided:
        self.seen.append(seen)
        self._following = asyncio.get_running_loop()
        return Decided(await self._decided.get(), f"fake-{len(self.seen)}")

    async def usage(self) -> ComputerUsage | UsageUnavailable:
        return self.meter

    async def status(self) -> Waking:
        return self.state

    async def wake(self, reason: str = "") -> Waking:
        if self.breaks:
            raise RuntimeError("the fake broker breaks, as a bug would")
        self.wakes += 1
        self.reasons.append(reason)
        return self._answers.pop(0) if self._answers else Waking("ready")
