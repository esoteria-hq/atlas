"""A task's Chrome as `Browsers` keeps it: its control, turns, display and what the user did to
its window."""

import asyncio
import contextlib
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from pathlib import Path

from cloud_computer.browser import Browser
from cloud_computer.display import Display
from cloud_computer.screen import Control
from cloud_computer.turns import Turns


@dataclass
class OwnedBrowser:
    task_id: str | None
    browser: Browser
    control: Control
    turns: Turns
    mutex: asyncio.Lock
    used: float
    display: Display | None = None
    screen_socket: Path | None = None
    requests: int = 0
    session_id: str | None = None
    frozen: bool = False
    freeze_lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    shown: bool = False
    shown_with_no_run: bool = False
    closed_by_the_user: bool = False
    form_waits_until: float = 0.0

    async def wait_unfrozen(self) -> None:
        """Through the freeze lock even when not frozen: a freeze already under way finishes
        first, so what follows never runs on pages frozen beneath it."""
        async with self.freeze_lock:
            if self.frozen and self.browser.running:
                await self.browser.set_pages_state("active")
                self.frozen = False

    def keeps_what_atlas_typed(self, now: float) -> bool:
        """Whether its page holds what a restart would lose: a send waiting for the user's yes,
        values a Secure Form typed, or a form the user is asked to fill."""
        return (
            self.browser.has_parked()
            or bool((held := self.browser.held_fills) and held.values())
            or self.form_waits_until > now
        )

    @property
    def window_open(self) -> bool:
        return self.shown and self.browser.running and not self.closed_by_the_user

    async def thawed_for_closing(self) -> None:
        """Thawed, so its pages' sign-ins are read from running pages as it closes; one that won't
        thaw still closes."""
        with contextlib.suppress(Exception):
            await self.wait_unfrozen()


@dataclass(frozen=True)
class Gap:
    """A gap between a task's browser requests (`Browsers.between_steps`): its Chrome's entry, or
    None while it has none, and whether no request of the task's is under way."""

    entry: OwnedBrowser | None
    free: bool = True


@asynccontextmanager
async def between_steps(
    owned: dict[str | None, OwnedBrowser], lock: asyncio.Lock, task_id: str | None, *, wait: bool
) -> AsyncGenerator[Gap]:
    """A gap between the task's browser requests, holding its mutex so a request that starts
    meanwhile waits; a task with no Chrome is always between steps. It waits for the step under way
    outside `lock`, which every task's browser shares, so other tasks' steps go on, then holds that
    lock too, so the task's Chrome can be started or replaced. With `wait` False (the pane changing
    the page's layout) it takes neither: a request under way makes the gap not `free`."""
    if not wait:
        entry = owned.get(task_id)
        if entry is None:
            yield Gap(None)
        elif entry.requests or entry.mutex.locked():
            yield Gap(entry, free=False)
        else:
            async with entry.mutex:
                yield Gap(entry)
        return
    while True:
        if (stepping := owned.get(task_id)) is not None:
            async with stepping.mutex:
                pass
        async with lock:
            entry = owned.get(task_id)
            if entry is None:
                yield Gap(None)
                return
            if entry.mutex.locked():
                continue
            async with entry.mutex:
                yield Gap(entry)
                return
