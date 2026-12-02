"""Moving in sends the move list once at a time: an ask that comes while another waits on the move
waits for it too, so no task works among files the cloud computer is still moving; a cloud
computer on the release before is sent it again only after a start, at no cost to each ask."""

import asyncio
from contextlib import closing
from typing import Any, cast

import pytest

from atlas.integrations.cloud_computer import CloudComputer
from atlas.integrations.cloud_computer_answers import OlderRelease
from atlas.store import home_moves
from atlas.store.db import connect
from atlas.tools.moving_in import move_in_once
from tests.waits import HANG_GUARD


def test_old_tasks_of_one_chat_get_separate_folders_for_their_old_paths() -> None:
    with closing(connect()) as database:
        database.execute(
            "INSERT INTO sessions (id, source, title, model, started_at, last_activity_at)"
            " VALUES ('chat', 'chat', 'Lead list', 'test', 1, 1)"
        )
        database.executemany(
            "INSERT INTO tasks (id, session_id, message_id, instruction, trigger, toolset,"
            " status, created_at, updated_at)"
            " VALUES (?, 'chat', 1, 'Build leads', '{}', '[]', 'completed', ?, ?)",
            [("monday", 1, 1), ("tuesday", 2, 2)],
        )

        assert home_moves.move_list(database)["tasks"] == [
            {"task_id": "monday", "name": "Lead list"},
            {"task_id": "tuesday", "name": "Lead list (1)"},
        ]


class _SlowMove:
    """A cloud computer whose move takes until the test lets it finish."""

    address = "https://cloud-computer.test"

    def __init__(self) -> None:
        self.finish = asyncio.Event()
        self.lists: list[Any] = []

    async def move_in(self, moves: Any) -> dict[str, Any]:
        self.lists.append(moves)
        await self.finish.wait()
        return {"projects": {}}


@pytest.mark.anyio
async def test_an_ask_during_the_move_waits_for_it_and_the_list_goes_once() -> None:
    computer = _SlowMove()
    with closing(connect()) as database:
        first = asyncio.ensure_future(
            move_in_once(database, cast(CloudComputer, computer), now=1.0)
        )
        await asyncio.sleep(0.01)
        second = asyncio.ensure_future(
            move_in_once(database, cast(CloudComputer, computer), now=2.0)
        )
        await asyncio.sleep(0.05)

        assert not first.done()
        assert not second.done()
        computer.finish.set()
        await asyncio.wait_for(asyncio.gather(first, second), HANG_GUARD)

        assert len(computer.lists) == 1
        assert home_moves.acknowledged(database, computer.address)


class _Wake:
    """The machine broker's side of a cloud computer: how often it started it, and every ask."""

    def __init__(self) -> None:
        self.starts = 0
        self.asked = 0

    async def awake(self, session_id: str | None) -> None:
        self.asked += 1


class _OlderRelease:
    """A cloud computer on the release before, which has no move-in."""

    address = "https://cloud-computer.test"

    def __init__(self) -> None:
        self.wake_recovery = _Wake()
        self.lists = 0

    async def move_in(self, moves: Any) -> dict[str, Any]:
        self.lists += 1
        raise OlderRelease("This cloud computer's release has no move-in yet.")


@pytest.mark.anyio
async def test_an_older_release_is_asked_again_only_after_a_start_and_asks_cost_no_wake() -> None:
    computer = _OlderRelease()
    with closing(connect()) as database:
        for now in (1.0, 2.0, 3.0):
            await move_in_once(database, cast(CloudComputer, computer), now=now)
        assert computer.lists == 1
        assert computer.wake_recovery.asked == 0

        computer.wake_recovery.starts += 1
        await move_in_once(database, cast(CloudComputer, computer), now=4.0)

        assert computer.lists == 2
        assert computer.wake_recovery.asked == 0
