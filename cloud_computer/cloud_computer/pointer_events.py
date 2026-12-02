"""Atomic CDP pointer mechanics: release the held button through every exit path."""

import asyncio
import random
import time
from collections.abc import AsyncGenerator, Awaitable, Callable, Sequence
from contextlib import asynccontextmanager
from typing import Literal

from cdp_use import CDPClient

from cloud_computer.async_cleanup import finish_cleanup
from cloud_computer.browser_errors import BrowserRefusal, PageStuck
from cloud_computer.human_input import GLIDE_STEP, glide, resting_on, rests_at


class Pointer:
    """An operation-local pointer; never retain this owner across model calls."""

    def __init__(
        self, client: CDPClient, on: str, x: float, y: float, modifiers: Sequence[str] = ()
    ) -> None:
        self._client, self._on = client, on
        self._x, self._y = x, y
        self._button: Literal["left", "right"] | None = None
        self._mask = sum(
            {"Alt": 1, "Control": 2, "Meta": 4, "Shift": 8}[key] for key in set(modifiers)
        )

    async def move(self, x: float, y: float) -> None:
        """Send one already checked point, preserving the held button and modifier flags."""
        self._x, self._y = x, y
        rests_at(self._on, (x, y))
        await self._client.send.Input.dispatchMouseEvent(
            params={
                "type": "mouseMoved",
                "x": x,
                "y": y,
                "button": self._button or "none",
                "buttons": 2 if self._button == "right" else 1 if self._button else 0,
                "modifiers": self._mask,
            },
            session_id=self._on,
        )

    async def glide(self, x: float, y: float) -> None:
        """Move to an already checked point as a hand does, from where the pointer rests on this
        page (`human_input.glide`); only the last point needs to be on the target."""
        assert self._button is None
        rand = random.Random()
        metrics = await self._client.send.Page.getLayoutMetrics(session_id=self._on)
        seen = (
            metrics["cssVisualViewport"]["clientWidth"],
            metrics["cssVisualViewport"]["clientHeight"],
        )
        for point in glide(resting_on(self._on, (x, y), rand), (x, y), seen, rand)[:-1]:
            await self.move(*point)
            await asyncio.sleep(rand.uniform(*GLIDE_STEP))
        await self.move(x, y)

    @asynccontextmanager
    async def held(self, button: Literal["left", "right"], count: int = 1) -> AsyncGenerator[None]:
        """Press once, then release the latest attempted point even if delivery is uncertain.

        Release drains through repeated cancellation. No new movement is sent by cleanup;
        the endpoint remains uncertain if a press/move/release response is lost.
        """
        assert self._button is None
        self._button = button
        try:
            await self._client.send.Input.dispatchMouseEvent(
                params={
                    "type": "mousePressed",
                    "x": self._x,
                    "y": self._y,
                    "button": button,
                    "buttons": 2 if button == "right" else 1,
                    "clickCount": count,
                    "modifiers": self._mask,
                },
                session_id=self._on,
            )
            yield
        finally:
            try:
                await finish_cleanup(
                    self._client.send.Input.dispatchMouseEvent(
                        params={
                            "type": "mouseReleased",
                            "x": self._x,
                            "y": self._y,
                            "button": button,
                            "buttons": 0,
                            "clickCount": count,
                            "modifiers": self._mask,
                        },
                        session_id=self._on,
                    )
                )
            finally:
                self._button = None


# How often a hold checks that Atlas still has the page.
_HOLD_CHECK_SECONDS = 0.1
# How many times the pointer follows a target its glide moved before the press checks refuse.
REAIMS = 2


async def click_sequence(
    pointer: Pointer,
    x: float,
    y: float,
    mode: str,
    check: Callable[[int], Awaitable[None]],
    *,
    hold: float = 0.0,
    still: Callable[[], None] = lambda: None,
    aim: Callable[[], Awaitable[tuple[float, float] | None]] | None = None,
) -> None:
    """Check before move (0) and every press; partial refusals require outcome reconciliation.
    Mode `hold` keeps the button down for `hold` seconds, checking `still` (that Atlas keeps
    control) throughout; a refusal mid-hold lets go at once and is an uncertain outcome.
    `aim` says where the target went when the glide moved it (a menu the pointer passed over
    opened above it), None while it stays; the pointer follows it there, as a person's eye
    does, a few times at most, and the checks before the press judge where it ended."""
    await check(0)
    await pointer.glide(x, y)
    for _ in range(REAIMS):
        if aim is None or (moved := await aim()) is None:
            break
        still()
        await pointer.glide(*moved)
    if mode == "hover":
        return
    attempted = False
    try:
        for count in range(1, 3 if mode == "double" else 2):
            await check(count)
            attempted = True
            async with pointer.held("right" if mode == "right" else "left", count):
                held_until = time.monotonic() + (hold if mode == "hold" else 0.0)
                while (left := held_until - time.monotonic()) > 0:
                    await asyncio.sleep(min(left, _HOLD_CHECK_SECONDS))
                    still()
    except BrowserRefusal:
        if attempted:
            raise PageStuck(
                "The pointer sequence stopped after input. Inspect before continuing."
            ) from None
        raise
