"""Execution cards sharing the same `scheduled_at` timestamp break ties by insertion order
(`rowid DESC`), never by random `task_id` ordering."""

import sqlite3
from contextlib import closing

from atlas.store import execution_attention, execution_cards, sessions
from atlas.store.db import connect

AT = 1_700_000_000.0


def _seed_card(
    database: sqlite3.Connection,
    task_id: str,
    *,
    title: str,
    scheduled_at: float = AT,
    open_item_id: str | None = None,
    shown_at: float | None = AT,
    visible: bool = True,
) -> None:
    session_id = f"session-{task_id}"
    sessions.create_session(database, session_id, source="job", model="gpt", now=scheduled_at)
    message_id = sessions.add_message(
        database, session_id, sessions.Message("user", title), now=scheduled_at
    )
    with database:
        database.execute(
            "INSERT INTO tasks(id,session_id,message_id,instruction,trigger,toolset,status,"
            "result,created_at,updated_at) VALUES(?,?,?,?,?,?,'completed','',?,?)",
            (task_id, session_id, message_id, title, "job", "routine", scheduled_at, scheduled_at),
        )
        database.execute(
            "INSERT INTO execution_cards(task_id,routine_id,title,scheduled_at,visible,"
            "communication,shown_at,open_item_id) VALUES(?,NULL,?,?,?,?,?,?)",
            (task_id, title, scheduled_at, int(visible), title, shown_at, open_item_id),
        )


def test_execution_cards_with_same_scheduled_at_order_newest_inserted_first() -> None:
    with closing(connect()) as database:
        with database:
            database.execute(
                "INSERT INTO open_items(id,goal_key,text,done_when,next,waiting_on,check_at,"
                "created_at,updated_at) VALUES('item-1','goal-1','Follow up','done','','them',"
                "NULL,?,?)",
                (AT, AT),
            )
        _seed_card(database, "zzzz", title="Earlier card", open_item_id="item-1")
        _seed_card(database, "aaaa", title="Newer card", open_item_id="item-1")

        listed = [card.task_id for card in execution_cards.list_cards(database)]
        assert listed == ["aaaa", "zzzz"]

        shown = [card.task_id for card in execution_cards.shown_cards(database, "item-1")]
        assert shown == ["aaaa", "zzzz"]

        assert execution_cards.item_card(database, "item-1", besides="other", now=AT) == "aaaa"

        _seed_card(database, "mmmm", title="Third card", open_item_id="item-1")
        third = execution_cards.find(database, "mmmm")
        assert third is not None
        earlier = [card.task_id for card in execution_cards.earlier(database, third)]
        assert earlier == ["aaaa", "zzzz"]

        execution_attention.set_aside(database, "zzzz", AT + 3600, AT)
        execution_attention.set_aside(database, "aaaa", AT + 3600, AT)
        aside = [card.task_id for card in execution_cards.set_aside_cards(database)]
        assert aside == ["aaaa", "zzzz"]
