"""Atlas kept off a site while the user holds Take over on a page there.

Tasks on one site never wait for each other; the user's Take over is the one exclusion
(`docs/adr/2026-10-29-sign-ins-are-saved-once-for-every-task.md`). A hold outlasts a restart
until Hand back. Every site the task's page shows during Take over is held too, including
the first site reached from a blank tab or a sign-in provider opened from another site.

Which of Atlas's routes are input here is the route table's (`routes.Route.control`): every route
the app runs under the browser's control is input, which a site the user holds refuses (`writer`),
unless it is declared `reads` (reads, evidence, pictures, waits, recordings, scrolling, moving
between tabs, opening an app, a password manager's status or connection). Opening a page is input
on the site it opens, and going back, forward or refreshing on the site it lands on
(`Route.lands`), so no held site's page, its sign-out address included, is opened from another
task.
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
# A legacy browser's hold, which has no task.
_NO_TASK = "legacy"
# A hold taken on a page with no site yet, kept under this mark and the task until placed.
_UNPLACED = "unplaced:"


class SiteHolds:
    def __init__(self, data: Path) -> None:
        folder = data / "site-holds"
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        self._file = folder / "holds.json"
        _carry_hold_over(data, self._file)
        # Site -> the task whose page there the user holds.
        self._held: dict[str, str] = (
            json.loads(self._file.read_text()) if self._file.exists() else {}
        )
        # Atlas's inputs under way on each site, which Take over lets finish.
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
        self, task_id: str | None, url: str, *, held: Callable[[], None]
    ) -> str | None:
        """Keep Atlas's other tasks off this page's site until Hand back, once the inputs they
        already began there have finished; a page with no site holds the first one it shows.
        `held` runs once the hold is placed, before that wait (Take over interrupts the task's
        own input there), and never when it is refused. Answers the hold this added, for
        `release` should the Take over itself fail."""
        holder = task_id or _NO_TASK
        site = _site(url)
        if site is None:
            added = _UNPLACED + holder
            self._held.setdefault(added, holder)
            _save(self._file, self._held)
            held()
            return added
        if self._held.get(site, holder) != holder:
            raise DisplayBusy(HELD_IN_ANOTHER_TASK)
        added = None if site in self._held else site
        self._held[site] = holder
        _save(self._file, self._held)
        held()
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
        """The tasks whose Take over holds a site."""
        return {task for task in self._held.values() if task != _NO_TASK}


def _site(url: str) -> str | None:
    """The page's web origin, as the private fill and the engine write one (a port only when it
    isn't the scheme's own); None for a page with none."""
    return page_origin(url) or None


def _carry_hold_over(data: Path, holds: Path) -> None:
    """Explicit site-account selections ended with saved sign-ins: a hold kept beside them moves
    here. Their folder stays on disk, read by nothing, so rolling back to the release before
    loses none of it; a later release removes it."""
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
