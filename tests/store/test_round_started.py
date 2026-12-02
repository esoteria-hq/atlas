"""Whether work is the hourly Round's (`round_started.by_the_round`), kept on the work as it is
admitted: the Round's run and the work it started stay the Round's however long they run, and
work carrying on its card is too; the user's answer, their press on an item's check and an item
their chat opened make the work and the item theirs
(docs/adr/2026-11-18-the-round-never-reads-money-apps.md)."""

import sqlite3
from collections.abc import Iterator
from contextlib import closing

import pytest

from atlas.store import (
    next_check_authority,
    next_checks,
    observations,
    open_items,
    round_started,
    round_wake_ups,
    task_directions,
    tasks,
)
from atlas.store.db import connect
from tests.store.work_origins import NOW, asked

GOAL = {
    "goal_key": "acme-renewal",
    "text": "Acme's renewal invoice is due.",
    "done_when": "Acme paid.",
    "next": "Look for the payment.",
    "waiting_on": "them",
    "check_at": NOW + 3600,
}


@pytest.fixture
def database() -> Iterator[sqlite3.Connection]:
    with closing(connect()) as database:
        yield database


def opened_by(
    database: sqlite3.Connection, task: tasks.Task, goal: str = "acme-renewal"
) -> open_items.Item:
    """An Open item `task`'s work opened, as `UpdateOpenItems` writes it."""
    values = {**GOAL, "goal_key": goal}
    item = open_items.add(database, values, evidence="Seen.", task_id=task.id, now=NOW)
    next_check_authority.keep(database, item.id, task, limits=[], ends_at=None)
    return item


def admitted(
    database: sqlite3.Connection, found: observations.Observation, kind: str | None
) -> tasks.Task:
    """The Wake-up `found` starts, its card of `kind`, as `events.enqueue` admits it; with no
    `kind`, a Comeback: a turn of Atlas's own in a chat, with no card."""
    receipt = observations.receive(database, found, NOW)
    wake_up = asked(
        database,
        "Look at the item.",
        trigger="chat" if kind is None else "event",
        directed=False,
    )
    observations.admit(database, receipt.id, wake_up.id)
    if kind is not None:
        database.execute(
            "INSERT INTO execution_cards(task_id,title,scheduled_at,origin_kind,origin_id,"
            "open_item_id) VALUES(?,'Acme',?,?,?,?)",
            (wake_up.id, NOW, kind, receipt.id, found.context["item"]),
        )
        round_started.admitted(database, wake_up.id)
    return wake_up


def round_wake_up(database: sqlite3.Connection, item_id: str) -> tasks.Task:
    """The Wake-up a Round starts for the item."""
    the_round = asked(database, "Go over the apps.", trigger="round")
    item = open_items.get(database, item_id)
    assert item is not None
    starter = round_wake_ups.Starter(the_round.id, "round")
    found = round_wake_ups.observation(item, "It is due today.", [], starter, NOW)
    return admitted(database, found, "event")


def started_by_the_round(
    database: sqlite3.Connection, goal: str = "acme-renewal"
) -> tuple[tasks.Task, str]:
    """A Wake-up the Round started for an Open item the Round opened, and the item."""
    item = opened_by(database, asked(database, "Go over the apps.", trigger="round"), goal)
    return round_wake_up(database, item.id), item.id


def check_fires(
    database: sqlite3.Connection, item_id: str, writer: tasks.Task, kind: str | None = "check"
) -> tasks.Task:
    """`writer` sets the item's Next check a day on, and it fires: a Wake-up, or a Comeback."""
    item = open_items.get(database, item_id)
    assert item is not None and item.check_at is not None
    values = {"check_at": item.check_at + 86400, "check_reason": "Look again tomorrow."}
    item = open_items.change(
        database, item.id, item.revision, values, evidence="Not yet.", task_id=writer.id, now=NOW
    )
    next_check_authority.keep(database, item.id, writer, limits=[], ends_at=None)
    return admitted(database, next_checks.observation(item, NOW), kind)


def test_the_rounds_wake_up_and_its_next_checks_stay_the_rounds_however_long_they_run(
    database: sqlite3.Connection,
) -> None:
    wake_up, item_id = started_by_the_round(database)

    later = wake_up
    for _ in range(40):  # Forty days of daily follow-up, each check setting the next.
        later = check_fires(database, item_id, later)

    assert round_started.by_the_round(database, wake_up)
    assert round_started.by_the_round(database, later)


def test_work_carrying_on_the_rounds_card_is_the_rounds(database: sqlite3.Connection) -> None:
    wake_up, _ = started_by_the_round(database)
    carried = asked(database, "News for the card.", trigger="event")
    database.execute("UPDATE tasks SET session_id=? WHERE id=?", (wake_up.session_id, carried.id))
    database.execute("INSERT INTO execution_followups VALUES(?,?)", (carried.id, wake_up.id))

    round_started.admitted(database, carried.id)

    assert round_started.by_the_round(database, carried)


def test_the_users_answer_in_the_rounds_work_makes_it_theirs(database: sqlite3.Connection) -> None:
    wake_up, _ = started_by_the_round(database)

    task_directions.add_authority(database, wake_up.id, "Yes, check Stripe for it.", now=NOW)

    assert not round_started.by_the_round(database, wake_up)


@pytest.mark.parametrize("kind", ["check", None])
def test_work_on_an_item_the_users_chat_opened_is_theirs_whoever_started_it(
    database: sqlite3.Connection, kind: str | None
) -> None:
    item = opened_by(database, asked(database, "Follow Acme's renewal until it is paid"))
    the_round = asked(database, "Go over the apps.", trigger="round")

    later = check_fires(database, item.id, the_round, kind=kind)

    assert not round_started.by_the_round(database, later)
    assert not round_started.by_the_round(database, round_wake_up(database, item.id))
