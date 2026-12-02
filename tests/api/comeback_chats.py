"""A chat whose turn opened an Open item, and the Comeback its due Next check starts there: what
the tests of Comebacks share."""

import json
import time
from collections.abc import Callable
from contextlib import closing
from datetime import UTC, datetime
from typing import Any

from atlas.store import open_items, tasks
from atlas.store.db import connect
from tests.api.open_item_steps import perform
from tests.api.rpc import Rpc
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation
from tests.store.work_origins import woken
from tests.waits import HANG_GUARD

WOKEN = "Nobody wrote. Open item"


def at(hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 10, 9, hour, minute, tzinfo=UTC)


def is_comeback(body: dict[str, Any]) -> bool:
    return WOKEN in json.dumps(conversation(body))


def wait_until(holds: Callable[[], bool]) -> None:
    deadline = time.monotonic() + HANG_GUARD
    while not holds():
        assert time.monotonic() < deadline, "the engine never got there"
        time.sleep(0.02)


def says(words: str) -> ToolCall:
    return ToolCall("SendToUser", {"content": words, "end_turn": True})


def chat_with_item(fake: FakeOpenAI, rpc: Rpc, check_at: float) -> tuple[str, str]:
    """A chat where the user is choosing a hotel, whose turn opened an Open item with its Next
    check at `check_at`; the chat and the item."""
    session = rpc.call("session.create")["session_id"]
    added = {
        "action": "add",
        "goal_key": "lisbon-hotel",
        "text": "The user is choosing between the Harbour and the Alfama hotel in Lisbon.",
        "done_when": "A hotel is booked, or the user drops it.",
        "next": "Ask which hotel to book.",
        "waiting_on": "user",
        "check_at": check_at,
        "check_reason": "the Harbour's rate was due to change",
        "evidence": "The user asked for a hotel in Lisbon and hasn't chosen.",
    }
    return session, str(perform(fake, rpc, session, added)["item"]["id"])


def check_rows(item: str) -> list[tuple[str, str | None]]:
    """The item's Wake-up inbox rows: each one's stage and the task it was admitted to."""
    with closing(connect()) as database:
        return database.execute(
            "SELECT stage,task_id FROM proactive_observations WHERE source='atlas.check' "
            "AND json_extract(context_json,'$.item')=? ORDER BY received_at",
            (item,),
        ).fetchall()


def turn_of(item: str) -> tasks.Task | None:
    """The work the item's latest admitted check row started."""
    rows = [task_id for stage, task_id in check_rows(item) if stage == "admitted" and task_id]
    if not rows:
        return None
    with closing(connect()) as database:
        return tasks.find(database, rows[-1])


def ended(item: str) -> bool:
    turn = turn_of(item)
    return turn is not None and tasks.terminal(turn)


def item_now(identifier: str) -> open_items.Item:
    with closing(connect()) as database:
        found = open_items.get(database, identifier)
    assert found is not None
    return found


def wake_up_at_work_on(item: str) -> str:
    """A Wake-up running on the item elsewhere, its lease live: the run a Comeback waits for."""
    with closing(connect()) as database:
        work = woken(database)
        database.execute(
            "UPDATE execution_cards SET open_item_id=? WHERE task_id=?", (item, work.id)
        )
        database.execute(
            "UPDATE tasks SET owner='another-engine',lease_until=? WHERE id=?",
            (at(23).timestamp(), work.id),
        )
        database.commit()
    return work.id


def done(task_id: str) -> None:
    with closing(connect()) as database:
        database.execute(
            "UPDATE tasks SET status='completed',owner=NULL,lease_until=0 WHERE id=?", (task_id,)
        )
        database.commit()


def move_check(item: str, moved_to: float | None) -> None:
    """The user moves the item's Next check (None clears it): a Comeback waiting on it is let go."""
    found = item_now(item)
    with closing(connect()) as database:
        open_items.change(
            database,
            item,
            found.revision,
            {"check_at": moved_to, "check_reason": "the user moved it"},
            evidence="The user moved the item's Next check.",
            task_id="",
            now=at(9, 6).timestamp(),
        )
