"""LinkedIn at a person's pace, so LinkedIn has no reason to restrict the rep's account.

Actions on LinkedIn's sites happen at least `pace` seconds apart (a random wait in that range),
pages opened there (navigate, click, back, keys) are counted per day, up to `daily_pages`, and
only a chat run may use them at all: a job or event never opens LinkedIn by itself. The day's
count is kept in the data folder, so a restart doesn't reset it.
"""

import asyncio
import json
import random
import time
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit


class NotForThisRun(Exception):
    """Only a chat run may use LinkedIn."""


class DayIsFull(Exception):
    """Today's LinkedIn pages are used up."""


class LinkedInPace:
    def __init__(
        self,
        data_dir: Path,
        *,
        hosts: tuple[str, ...] = ("linkedin.com",),
        pace: tuple[float, float] = (8.0, 20.0),
        daily_pages: int = 80,
        clock: Callable[[], float] = time.time,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self._count_file = data_dir / "linkedin-pages.json"
        self._hosts = hosts
        self._pace = pace
        self.daily_pages = daily_pages
        self._clock = clock
        self._sleep = sleep
        self._last_action = 0.0

    def covers(self, url: str) -> bool:
        """Whether `url` is on one of LinkedIn's sites."""
        host = (urlsplit(url).hostname or "").lower()
        return any(host == site or host.endswith(f".{site}") for site in self._hosts)

    async def before(self, *, trigger: str, opens_a_page: bool) -> None:
        """Wait for LinkedIn's pace before an action there, counting it when it opens a page.
        NotForThisRun for anything but a chat run; DayIsFull past the day's pages."""
        if trigger != "chat":
            raise NotForThisRun
        if opens_a_page and self._pages_today() >= self.daily_pages:
            raise DayIsFull
        wait = self._last_action + random.uniform(*self._pace) - self._clock()
        if wait > 0:
            await self._sleep(wait)
        self._last_action = self._clock()
        if opens_a_page:
            self._count_page()

    def _today(self) -> str:
        return datetime.fromtimestamp(self._clock(), UTC).date().isoformat()

    def _pages_today(self) -> int:
        try:
            counted = json.loads(self._count_file.read_text())
        except (OSError, ValueError):
            return 0
        return int(counted.get("pages", 0)) if counted.get("day") == self._today() else 0

    def _count_page(self) -> None:
        pages = self._pages_today() + 1
        self._count_file.write_text(json.dumps({"day": self._today(), "pages": pages}))
