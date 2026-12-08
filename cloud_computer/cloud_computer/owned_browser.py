"""A task's Chrome as `Browsers` keeps it: its control, turns, display and what the user did to
its window."""

import asyncio
import contextlib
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

    async def thawed_for_closing(self) -> None:
        """Thawed, so its pages' sign-ins are read from running pages as it closes; one that won't
        thaw still closes."""
        with contextlib.suppress(Exception):
            await self.wait_unfrozen()
