"""At most the day's limit of notices ring for cards Atlas brought unasked (.scratch/proactivity/
spec.md); a card with a specific urgent reason rings past it, and urgency says how soon a card
needs the user."""

from contextlib import closing
from datetime import UTC, datetime

import pytest

from atlas import paths
from atlas.store import card_urgency, execution_cards, notifications, open_items
from atlas.store.db import connect
from tests.api.document_records import work

AT = datetime(2026, 10, 9, 15, 0, tzinfo=UTC)
NOW = AT.timestamp()


def rang(count: int) -> list[str]:
    """`count` cards whose notices rang today, by task."""
    tasks = [work("chat", f"Card {number}", AT).id for number in range(count)]
    with closing(connect()) as database:
        session = database.execute(
            "SELECT session_id FROM tasks WHERE id=?", (tasks[0],)
        ).fetchone()
        for task in tasks:
            database.execute(
                "INSERT INTO task_notifications(id,task_id,session_id,kind,heading,created_at,"
                "unasked) VALUES(?,?,?,'question','h',?,1)",
                (f"n-{task}", task, session[0], NOW - 60),
            )
        database.commit()
    return tasks


def test_cards_ring_until_the_days_limit_then_arrive_quietly_unless_urgent() -> None:
    paths.config_file().write_text("proactivity:\n  daily_notifications: 3\n")
    cards = rang(2)
    with closing(connect()) as database:
        assert notifications.may_ring(database, cards[0], NOW)
    more = rang(1)
    with closing(connect()) as database:
        assert not notifications.may_ring(database, more[0], NOW)
        notifications.urgent(database, more[0], "The budget runs out tonight.", NOW)
        assert notifications.may_ring(database, more[0], NOW)


def test_a_withdrawn_notice_and_a_second_notice_for_one_card_leave_room_under_the_limit() -> None:
    paths.config_file().write_text("proactivity:\n  daily_notifications: 3\n")
    cards = rang(2)
    with closing(connect()) as database:
        notifications.settle(database, [cards[0]])
        database.execute(
            "INSERT INTO task_notifications(id,task_id,session_id,kind,heading,created_at,"
            "unasked,device_id,delivered) SELECT 'again',task_id,session_id,kind,heading,"
            "created_at,1,'mac',1 FROM task_notifications WHERE task_id=?",
            (cards[1],),
        )
        database.execute(
            "UPDATE task_notifications SET device_id='mac',delivered=1 WHERE task_id=?",
            (cards[1],),
        )
        database.commit()
    more = rang(1)
    with closing(connect()) as database:
        assert notifications.may_ring(database, more[0], NOW)


def test_urgency_follows_the_items_deadline() -> None:
    task = work("chat", "Renewal", AT)
    with closing(connect()) as database:
        item = open_items.add(
            database,
            {
                "goal_key": "g",
                "text": "Renewal",
                "done_when": "Signed",
                "waiting_on": "them",
                "check_at": None,
                "deadline": NOW + 3600,
            },
            evidence="The contract.",
            task_id="",
            now=NOW,
        )
        database.execute(
            "INSERT INTO execution_cards(task_id,routine_id,title,scheduled_at,origin_kind,"
            "origin_id,open_item_id) VALUES(?,NULL,'Renewal',?,'event','o',?)",
            (task.id, NOW, item.id),
        )
        card = execution_cards.find(database, task.id)
        assert card is not None
        assert card_urgency.of(database, card, now=NOW) == "now"
        assert card_urgency.of(database, card, now=NOW - 2 * 86400) == "whenever"


def test_a_notice_for_an_unasked_card_settles_before_a_device_may_show_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(notifications, "SETTLE", 120.0)
    task = work("chat", "Atlas asked about the renewal", AT)
    with closing(connect()) as database:
        database.execute(
            "INSERT INTO execution_cards(task_id,routine_id,title,scheduled_at,origin_kind,"
            "origin_id,visible) VALUES(?,NULL,'Renew Acme?',?,'event','o',1)",
            (task.id, NOW),
        )
        database.commit()
        notifications.tell(database, task.id, "question", NOW)
        (lease,) = database.execute(
            "SELECT lease_until FROM task_notifications WHERE task_id=?", (task.id,)
        ).fetchone()
    assert lease == NOW + 120.0


def test_at_the_limit_a_card_that_already_rang_gets_no_second_notice() -> None:
    paths.config_file().write_text("proactivity:\n  daily_notifications: 2\n")
    [other] = rang(1)
    task = work("chat", "Atlas asked about the renewal", AT)
    with closing(connect()) as database:
        database.execute(
            "INSERT INTO execution_cards(task_id,routine_id,title,scheduled_at,origin_kind,"
            "origin_id,visible) VALUES(?,NULL,'Renew Acme?',?,'event','o',1)",
            (task.id, NOW),
        )
        notifications.tell(database, task.id, "approval", NOW)
        database.execute(
            "UPDATE task_notifications SET device_id='mac',delivered=1 WHERE task_id=?",
            (task.id,),
        )
        assert not notifications.may_ring(database, other, NOW + 60)

        notifications.tell(database, task.id, "question", NOW + 60)

        (count,) = database.execute(
            "SELECT count(*) FROM task_notifications WHERE task_id=?", (task.id,)
        ).fetchone()
    assert count == 1
