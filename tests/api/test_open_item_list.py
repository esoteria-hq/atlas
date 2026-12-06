"""`open_item.list` reads the open items for Operations' `Still open`: each with its heading,
whose move it is, since when, its deadline, its next check, its people, the work area of the task
that started it and the chat that task is in; the user's moves first, then the nearest deadline,
then the oldest; paged, and with an area, only that area's. A closed item is not listed, and
nothing else about an item is sent."""

import sqlite3
import uuid
from collections.abc import Iterator
from contextlib import closing
from typing import Any

import pytest

from atlas.store import chat_areas, open_items, sessions, tasks
from atlas.store.db import connect
from atlas.work_areas import WorkArea
from tests.api.rpc import Rpc

type Json = dict[str, Any]

NOW = 1_796_000_000.0
DAY = 86_400.0


@pytest.fixture
def database(rpc: Rpc) -> Iterator[sqlite3.Connection]:
    with closing(connect()) as database:
        yield database


def a_chat(database: sqlite3.Connection, area: WorkArea | None) -> str:
    """A chat started from `area`'s page (none: from no page); its session id."""
    session_id = uuid.uuid4().hex
    sessions.create_session(database, session_id, source="chat", model="gpt-6-luna", now=NOW)
    chat_areas.started_from(database, session_id, area=area, starter=None)
    return session_id


def work_in(
    database: sqlite3.Connection, session_id: str, parent: tasks.Task | None = None
) -> tasks.Task:
    """A finished task of the chat `session_id`: its own turn, or a Subagent of `parent`'s."""
    if parent is not None:
        session_id = uuid.uuid4().hex
        sessions.create_session(database, session_id, source="job", model="gpt-6-luna", now=NOW)
    message = sessions.add_message(
        database, session_id, sessions.Message("user", "Look into it"), now=NOW
    )
    task = tasks.begin(
        database,
        session_id=session_id,
        message_id=message,
        instruction="Look into it",
        trigger="chat",
        toolset="chat",
        owner="test",
        now=NOW,
        parent_id=parent.id if parent else None,
    )
    database.execute("UPDATE tasks SET status='completed' WHERE id=?", (task.id,))
    database.commit()
    return task


def opened(
    database: sqlite3.Connection, by: tasks.Task, heading: str, days_ago: float, **values: Any
) -> open_items.Item:
    return open_items.add(
        database,
        {
            "goal_key": heading.lower().replace(" ", "-"),
            "text": heading,
            "done_when": f"{heading} is done.",
            "waiting_on": "them",
            "people": [],
            "check_at": NOW + DAY,
            **values,
        },
        evidence="Seeded.",
        task_id=by.id,
        now=NOW - days_ago * DAY,
    )


def headings(answer: Json) -> list[str]:
    return [item["heading"] for item in answer["items"]]


def test_each_open_item_says_what_whose_move_since_when_its_deadline_and_where_it_started(
    rpc: Rpc, database: sqlite3.Connection
) -> None:
    ops = a_chat(database, "operations")
    lease = opened(
        database,
        work_in(database, ops),
        "Office lease renewal",
        6,
        waiting_on="them",
        people=["Dana Reyes", "Sam Wu"],
        deadline=NOW + 3 * DAY,
        check_reason="Dana said she would send the signed copy Friday",
        notes="The landlord wants the signed copy before the 1st.",
    )

    [item] = rpc.call("open_item.list")["items"]

    assert item == {
        "id": lease.id,
        "heading": "Office lease renewal",
        "whose_move": "them",
        "people": ["Dana Reyes", "Sam Wu"],
        "since": NOW - 6 * DAY,
        "deadline": NOW + 3 * DAY,
        "next_check": NOW + DAY,
        "area": "operations",
        "session_id": ops,
    }, "an item says only what Operations draws, never its notes, sources or check's reason"


def test_the_users_moves_come_first_then_the_nearest_deadline_then_the_oldest(
    rpc: Rpc, database: sqlite3.Connection
) -> None:
    work = work_in(database, a_chat(database, "operations"))
    opened(database, work, "Oldest with no deadline", 9)
    opened(database, work, "Newer with no deadline", 1)
    opened(database, work, "Due in a week", 2, deadline=NOW + 7 * DAY)
    opened(database, work, "Due tomorrow", 3, deadline=NOW + DAY)
    opened(database, work, "Yours, no deadline", 4, waiting_on="user")
    opened(database, work, "Yours, due Friday", 5, waiting_on="user", deadline=NOW + 4 * DAY)

    assert headings(rpc.call("open_item.list")) == [
        "Yours, due Friday",
        "Yours, no deadline",
        "Due tomorrow",
        "Due in a week",
        "Oldest with no deadline",
        "Newer with no deadline",
    ]


def test_items_are_paged_and_an_area_lists_only_its_own(
    rpc: Rpc, database: sqlite3.Connection
) -> None:
    ops = work_in(database, a_chat(database, "operations"))
    sales = work_in(database, a_chat(database, "sales"))
    nowhere = work_in(database, a_chat(database, None))
    for n in range(5):
        opened(database, ops, f"Vendor quote {n}", 10 - n)
    opened(database, sales, "Acme pilot order form", 3)
    opened(database, nowhere, "Dentist appointment", 2)
    # A Subagent's item is the area of the chat its work is for, and opens that chat.
    helper = work_in(database, "", parent=ops)
    opened(database, helper, "Security review answers", 1)

    first = rpc.call("open_item.list", {"area": "operations", "limit": 4})
    rest = rpc.call("open_item.list", {"area": "operations", "offset": 4, "limit": 4})

    assert headings(first) == [f"Vendor quote {n}" for n in range(4)]
    assert (first["total"], first["next_offset"]) == (6, 4)
    assert headings(rest) == ["Vendor quote 4", "Security review answers"]
    assert (rest["total"], rest["next_offset"]) == (6, None)
    assert rest["items"][1]["session_id"] == ops.session_id
    every = rpc.call("open_item.list")
    assert every["total"] == 8
    assert {i["heading"]: i["area"] for i in every["items"]}["Dentist appointment"] is None
    assert headings(rpc.call("open_item.list", {"area": "sales"})) == ["Acme pilot order form"]
    assert rpc.call("open_item.list", {"area": "marketing"}) == {
        "items": [],
        "total": 0,
        "next_offset": None,
    }


def test_a_closed_item_is_not_listed(rpc: Rpc, database: sqlite3.Connection) -> None:
    work = work_in(database, a_chat(database, "operations"))
    done = opened(database, work, "Booked the team dinner", 2)
    opened(database, work, "Q1 offsite venue", 1)
    open_items.change(
        database,
        done.id,
        done.revision,
        {},
        evidence="Booked.",
        task_id=work.id,
        now=NOW,
        resolution="fulfilled",
    )

    assert headings(rpc.call("open_item.list")) == ["Q1 offsite venue"]


def test_an_item_atlas_follows_no_more_has_no_next_check(
    rpc: Rpc, database: sqlite3.Connection
) -> None:
    work = work_in(database, a_chat(database, "operations"))
    opened(database, work, "Following", 3)
    for monitoring in ("paused", "stopped"):
        opened(
            database,
            work,
            monitoring.capitalize(),
            2,
            monitoring=monitoring,
            inactive_reason=f"The user {monitoring} it.",
        )

    checks = {i["heading"]: i["next_check"] for i in rpc.call("open_item.list")["items"]}

    assert checks == {"Following": NOW + DAY, "Paused": None, "Stopped": None}
