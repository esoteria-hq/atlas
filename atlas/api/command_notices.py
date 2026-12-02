"""Following the background commands tasks started on the cloud computer: each one's saved receipt
is read by its command id until it ends, keeping the line its watch matched and how it ended for
its run to be told (`store.background_commands`). A receipt is read only while the machine is
awake, never waking it (a command ends with the machine's time, and its receipt waits on its
disk). A read that fails, for any reason, is tried again on the next pass, the other commands read
meanwhile; a command still unread past its time limit and allowance is taken as ended, outcome
unknown.
"""

import logging
import sqlite3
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


async def follow(database: sqlite3.Connection, computer: CloudComputer, now: float) -> None:
    """Read every followed command's receipt once, while the cloud computer is awake. Never
    raises for one command's read."""

    async def read(followed: Followed) -> None:
        asker = Asker(followed.session_id, followed.trigger, followed.task_id, followed.epoch)
        receipt = await computer.command_status_if_awake(followed.command_id, asker)
        background_commands.observed(database, followed.command_id, receipt)

    await read_each(
        background_commands.following(database),
        now,
        read=read,
        gave_up=lambda followed: background_commands.observed(
            database, followed.command_id, GAVE_UP
        ),
        named=lambda followed: f"background command {followed.command_id}",
    )
