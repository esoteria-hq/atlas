"""Following the background commands tasks started on the cloud computer: each one's saved receipt
is read by its command id until it ends, keeping the line its watch matched and how it ended for
its run to be told (`store.background_commands`)."""

import logging
import sqlite3
import time
from collections.abc import Awaitable, Callable, Iterable
from typing import Protocol

from atlas.integrations.cloud_computer import Asker, CloudComputer, CloudComputerError
from atlas.store import background_commands
from atlas.store.background_commands import Followed

logger = logging.getLogger(__name__)

# The receipt a command is given when the cloud computer never said how it ended.
GAVE_UP: dict[str, object] = {
    "status": "unknown",
    "output": "Atlas couldn't read how it ended: the cloud computer didn't say by its time limit.",
}


# A command still running is read again once it has run this share longer, never within
# `_SOONEST` seconds: its end is told soon for how long it took, and a long one asks little.
_SHARE = 0.02
_SOONEST = 0.5
# Seconds a look waits at least after the last, so commands due together are read in one.
_TOGETHER = 0.1


class Timed(Protocol):
    """Something followed until its time limit."""

    @property
    def give_up_at(self) -> float: ...


async def read_each[T: Timed](
    followed: Iterable[T],
    now: float,
    *,
    read: Callable[[T], Awaitable[None]],
    gave_up: Callable[[T], None],
    named: Callable[[T], str],
    again: tuple[type[Exception], ...] = (CloudComputerError,),
) -> None:
    """Read each followed one once (`read`), one past its time limit taken as ended (`gave_up`):
    a read failing with `again` is tried on the next pass, and any other is logged under its
    name, the others read meanwhile."""
    for each in followed:
        if now >= each.give_up_at:
            gave_up(each)
            continue
        try:
            await read(each)
        except again:
            continue
        except Exception:
            logger.exception("reading %s failed", named(each))


class CommandFollower:
    """Follows the background commands still running, reading each when it is due."""

    def __init__(self, database: sqlite3.Connection) -> None:
        self._database = database
        # When each followed command is next read, on the real clock.
        self._due: dict[str, float] = {}

    async def look(self, computer: CloudComputer | None, now: float, *, slowest: float) -> None:
        """Read each command that is due once, while the cloud computer is awake: a new one at
        once, one still running by its time so far, at most `slowest` seconds later, and one whose
        read failed `slowest` later. Never raises for one command's read."""
        # Nothing is due again before `slowest` unless this look says so, even one that raises.
        known, self._due = self._due, {}
        if computer is None:
            return
        # real clock: when each command is next read
        moment = time.monotonic()
        due: list[Followed] = []
        for each in background_commands.following(self._database):
            when = known.get(each.command_id, moment)
            if when <= moment:
                due.append(each)
                when = moment + slowest
            self._due[each.command_id] = when
        await read_each(
            due,
            now,
            read=lambda each: self.read(each, computer, now, slowest),
            gave_up=lambda each: background_commands.observed(
                self._database, each.command_id, GAVE_UP
            ),
            named=lambda each: f"background command {each.command_id}",
        )

    async def read(
        self, followed: Followed, computer: CloudComputer, now: float, slowest: float
    ) -> None:
        asker = Asker(followed.session_id, followed.trigger, followed.task_id, followed.epoch)
        receipt = await computer.command_status_if_awake(followed.command_id, asker)
        background_commands.observed(self._database, followed.command_id, receipt)
        soon = max(_SOONEST, (now - followed.started_at) * _SHARE)
        # real clock: when each command is next read
        self._due[followed.command_id] = time.monotonic() + min(slowest, soon)

    def next_look(self, *, slowest: float) -> float:
        """Seconds until the next command is due, `slowest` when none is followed."""
        # real clock: when each command is next read
        left = min(self._due.values(), default=float("inf")) - time.monotonic()
        return min(slowest, max(_TOGETHER, left))
