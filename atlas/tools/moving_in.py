"""Moving in, from the engine: the first time it meets a cloud computer on this release, it sends
the move list (`atlas.store.home_moves`) and the cloud computer moves its old folders into the
home folder (docs/adr/2026-10-31-one-home-folder-on-the-cloud-computer.md)."""

import asyncio
import logging
import shutil
import sqlite3

import httpx

from atlas import paths
from atlas.integrations.cloud_computer import CloudComputer, CloudComputerError
from atlas.integrations.cloud_computer_answers import OlderRelease
from atlas.skills import management
from atlas.store import home_moves, task_folders

logger = logging.getLogger(__name__)
# The move on its way to each cloud computer, by its address: an ask that comes meanwhile waits
# for it, so no task works among files still moving.
_moving: dict[str, asyncio.Task[None]] = {}
# The cloud computers on the release before, which has no move-in, by their address, with how often
# the machine broker had started them then: not sent the list again until it starts them again,
# when they wake on the new release.
_older_releases: dict[str, int] = {}


async def move_in_once(
    database: sqlite3.Connection,
    computer: CloudComputer,
    *,
    now: float,
) -> None:
    """Send `computer` the move list unless it acknowledged one, then keep the skills found in
    the moved Project folders as the user's own and give a routine with one Project that
    Project's moved folder. Returns once the move is done, however many ask at once (each waits
    for the one move); a caller stopped while it waits leaves it going. Never raises: a cloud
    computer that didn't answer is sent it again on the next ask, one on the older release only
    once the machine broker next started it."""
    address = computer.address
    if address in _older_releases and not _started_since_refusing(computer):
        return
    if home_moves.acknowledged(database, address):
        return
    moving = _moving.get(address)
    if moving is None:
        moving = asyncio.ensure_future(_move_in(database, computer, now=now))
        _moving[address] = moving
        moving.add_done_callback(lambda _: _moving.pop(address, None))
    await asyncio.shield(moving)


def _started_since_refusing(computer: CloudComputer) -> bool:
    """Whether a wake since the refusal saw the machine broker start the cloud computer: the
    asks' own wakes count it, the ask that starts it included, which then sends the list."""
    if computer.wake_recovery.starts == _older_releases.get(computer.address):
        return False
    _older_releases.pop(computer.address, None)
    return True


async def _move_in(database: sqlite3.Connection, computer: CloudComputer, *, now: float) -> None:
    try:
        answer = await computer.move_in(home_moves.move_list(database))
    except OlderRelease:
        _older_releases[computer.address] = computer.wake_recovery.starts
        logger.info("The cloud computer is on the release before moving in; asking once it wakes.")
        return
    except (CloudComputerError, httpx.HTTPError) as error:
        logger.warning("The cloud computer didn't move its old folders in yet: %s", error)
        return
    for skill in answer.get("skills", []):
        try:
            management.install(skill["files"])
        except (ValueError, KeyError, TypeError, UnicodeDecodeError) as error:
            # A skill of that name is the user's own already, or the package isn't a skill.
            logger.info("A moved Project's skill was not kept: %s", error)
    moved = answer.get("projects", {})
    for project_id, routine_id in home_moves.sole_projects(database):
        if project_id in moved:
            task_folders.take_over(database, routine_id, moved[project_id], now=now)
    shutil.rmtree(paths.old_project_skills_dir(), ignore_errors=True)
    home_moves.acknowledge(
        database,
        computer.address,
        now=now,
        folders=moved.values(),
        tasks=answer.get("tasks", []),
    )
