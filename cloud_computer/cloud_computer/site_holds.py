"""Atlas kept off a site while the user holds Take over on a page there
(docs/adr/2026-10-29-sign-ins-are-saved-once-for-every-task.md).
"""

import asyncio
import json
import os
from collections.abc import AsyncGenerator, Callable
from contextlib import asynccontextmanager
from pathlib import Path

from cloud_computer.browsers import DisplayBusy
from cloud_computer.contracts_private_fill import page_origin
from cloud_computer.file_flags import NOFOLLOW

HELD_BY_USER = (
    "The user is using this site on the Screen with Take over. Atlas stays off the site "
    "until they hand back."
)
HELD_IN_ANOTHER_TASK = (
    "The user holds Take over on this site in another task. Hand that one back first."
)
_NO_TASK = "legacy"
_UNPLACED = "unplaced:"


class SiteHolds:
    def __init__(self, data: Path) -> None:
        folder = data / "site-holds"
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        self._file = folder / "holds.json"
        _carry_hold_over(data, self._file)
        self._held: dict[str, str] = (
            json.loads(self._file.read_text()) if self._file.exists() else {}
        )
        self._acting: dict[str, int] = {}
        self._settled = asyncio.Condition()

    @asynccontextmanager
    async def writer(
        self, url: str, page_of: Callable[[str], str] = lambda _: ""
    ) -> AsyncGenerator[None]:
        """Admit one of Atlas's inputs on `url`'s site, unless the user holds Take over there.
        `page_of` gives the address a holding task's page shows now, which places a hold taken
        on a page with no site."""
        self._place(page_of)
        site = _site(url)
        if site is None:
            yield
            return
        if site in self._held:
            raise DisplayBusy(HELD_BY_USER)
        self._acting[site] = self._acting.get(site, 0) + 1
        try:
            yield
        finally:
            self._acting[site] -= 1
            async with self._settled:
                self._settled.notify_all()

    async def take_over(
        self, task_id: str | None, url: str, *, once_held: Callable[[], None]
    ) -> str | None:
        """Keep Atlas's other tasks off this page's site until Hand back, once the inputs they
        already began there have finished; a page with no site holds the first one it shows.
        `once_held` runs once the hold is placed, before that wait (Take over interrupts the task's
        own input there), and never when it is refused. Answers the hold this added, for
        `release` should the Take over itself fail."""
        holder = task_id or _NO_TASK
        site = _site(url)
        if site is None:
            added = _UNPLACED + holder
            self._held.setdefault(added, holder)
            _save(self._file, self._held)
            once_held()
            return added
        if self._held.get(site, holder) != holder:
            raise DisplayBusy(HELD_IN_ANOTHER_TASK)
        added = None if site in self._held else site
        self._held[site] = holder
        _save(self._file, self._held)
        once_held()
        async with self._settled:
            await self._settled.wait_for(lambda: not self._acting.get(site))
        return added

    def release(self, hold: str | None) -> None:
        """Drop one hold `take_over` added, when the Take over it began didn't happen."""
        if hold is not None and self._held.pop(hold, None) is not None:
            _save(self._file, self._held)

    def _place(self, page_of: Callable[[str], str]) -> None:
        changed = False
        for task in set(self._held.values()):
            site = _site(page_of(task))
            if site is not None and site not in self._held:
                self._held.pop(_UNPLACED + task, None)
                self._held[site] = task
                changed = True
        if changed:
            _save(self._file, self._held)

    def hand_back(self, task_id: str | None) -> None:
        """Release every site this task's Take over held, at Hand back or as the task goes."""
        self._held = {
            site: task for site, task in self._held.items() if task != (task_id or _NO_TASK)
        }
        _save(self._file, self._held)

    def tasks_holding(self) -> set[str]:
        return {task for task in self._held.values() if task != _NO_TASK}


def _site(url: str) -> str | None:
    return page_origin(url) or None


def _carry_hold_over(data: Path, holds: Path) -> None:
    old = data / "site-accounts"
    if not old.is_dir() or old.is_symlink():
        return
    kept = old / "human-holds.json"
    if kept.is_file() and not kept.is_symlink() and not holds.exists():
        _save(holds, json.loads(kept.read_text()))


def _save(path: Path, value: object) -> None:
    temporary = path.with_suffix(".next")
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | NOFOLLOW, 0o600)
    with os.fdopen(descriptor, "w") as file:
        json.dump(value, file)
        file.flush()
        os.fsync(file.fileno())
    temporary.replace(path)
