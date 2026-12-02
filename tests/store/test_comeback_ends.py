"""A Comeback's turn ends its Open item's check as a check's Wake-up does, found through the
firing's row: a later Next check it wrote is kept, a quiet end clears it, a failure sets it again
with backoff and, once it repeats, raises the item's one stuck card; the user's Stop ends following
the item; and it is one run per Open item, holding and waiting on the item as a check does while
the user's own turns hold nothing
(docs/adr/2026-11-16-a-due-check-on-a-chats-item-comes-back-in-that-chat.md)."""

import sqlite3
from contextlib import closing

from atlas.store import (
    next_checks,
    open_item_runs,
    open_items,
    stuck_cards,
    tasks,
    wake_up_ends,
)
from atlas.store.db import connect
from tests.store.comeback_turns import DUE, came_back, chats_item, drafted, item_now, sends
from tests.store.work_origins import asked, woken

FAILED = "Atlas's model couldn't take this request."


def test_a_quiet_comeback_leaves_the_item_open_and_waiting_for_news() -> None:
    with closing(connect()) as database:
        chat, item = chats_item(database)
        turn = came_back(database, chat, item.id, DUE + 60)

        assert tasks.finish(database, turn, "completed", now=DUE + 120)

        ended = item_now(database, item.id)
        assert (ended.status, ended.monitoring, ended.check_at) == ("open", "active", None)


def test_a_later_next_check_the_comeback_wrote_is_kept() -> None:
    with closing(connect()) as database:
        chat, item = chats_item(database)
        turn = came_back(database, chat, item.id, DUE + 60)
        later = DUE + 86400
        open_items.change(
            database,
            item.id,
            item.revision,
            {"check_at": later, "check_reason": "the Harbour's offer ends tomorrow"},
            evidence="Looked again; nothing new.",
            task_id=turn.id,
            now=DUE + 90,
        )

        assert tasks.finish(database, turn, "completed", now=DUE + 120)

        assert item_now(database, item.id).check_at == later


def test_a_failed_comeback_tries_again_later_and_tells_the_user_once_it_repeats() -> None:
    """15 minutes after the first failure, with no card; 30 after the second, with the item's one
    stuck card and its Try again."""
    with closing(connect()) as database:
        chat, item = chats_item(database)
        first = came_back(database, chat, item.id, DUE)

        assert tasks.finish(database, first, "failed", now=DUE, result=FAILED)
        assert item_now(database, item.id).check_at == DUE + 900
        assert not stuck_cards.raised(database, next_checks.STUCK + item.id)

        second = came_back(database, chat, item.id, DUE + 900)
        assert tasks.finish(database, second, "failed", now=DUE + 900, result=FAILED)

        again = item_now(database, item.id)
        assert (again.monitoring, again.check_at) == ("active", DUE + 900 + 1800)
        assert stuck_cards.raised(database, next_checks.STUCK + item.id)


def test_the_users_stop_on_a_comeback_stops_following_its_item() -> None:
    with closing(connect()) as database:
        chat, item = chats_item(database)
        turn = came_back(database, chat, item.id, DUE + 60)

        tasks.stop(database, turn.id, now=DUE + 90)

        stopped = item_now(database, item.id)
        assert (stopped.status, stopped.monitoring, stopped.check_at) == ("open", "stopped", None)


def test_a_comeback_and_a_wake_up_on_one_item_wait_for_each_other() -> None:
    with closing(connect()) as database:
        chat, item = chats_item(database)
        turn = came_back(database, chat, item.id, DUE + 60)
        news = woken(database)
        database.execute(
            "UPDATE execution_cards SET open_item_id=? WHERE task_id=?", (item.id, news.id)
        )

        assert f"item:{item.id}" in open_item_runs.keys(database, turn.id)
        assert open_item_runs.held_by(database, news, now=DUE + 60, owner="engine") == turn.id
        assert open_item_runs.held_by(database, turn, now=DUE + 60, owner="engine") == news.id


def test_the_users_own_turns_in_that_chat_hold_nothing() -> None:
    with closing(connect()) as database:
        chat, item = chats_item(database)
        news = woken(database)
        database.execute(
            "UPDATE execution_cards SET open_item_id=? WHERE task_id=?", (item.id, news.id)
        )
        typed = asked(database, "Which hotel has the better breakfast?")

        assert open_item_runs.keys(database, chat.id) == frozenset()
        assert open_item_runs.held_by(database, typed, now=DUE, owner="engine") is None
        assert open_item_runs.touch(database, typed, [item.id], now=DUE) is None


def _end(database: sqlite3.Connection, turn: tasks.Task) -> wake_up_ends.End:
    [(row,)] = database.execute(
        "SELECT id FROM proactive_observations WHERE task_id=?", (turn.id,)
    ).fetchall()
    return wake_up_ends.of(database, [row], now=DUE + 600)[row]


def test_a_comeback_that_left_a_card_ends_saying_so() -> None:
    with closing(connect()) as database:
        chat, item = chats_item(database)
        turn = came_back(database, chat, item.id, DUE + 60)
        drafted(database, turn)
        assert tasks.finish(database, turn, "completed", now=DUE + 120)

        assert _end(database, turn).said == "done, told: it left a card in its chat"


def test_a_comeback_that_spoke_and_left_a_card_ends_saying_both() -> None:
    with closing(connect()) as database:
        chat, item = chats_item(database)
        turn = came_back(database, chat, item.id, DUE + 60)
        sends(database, turn, "I drafted the email to the Harbour.")
        drafted(database, turn)
        assert tasks.finish(database, turn, "completed", now=DUE + 120)

        assert _end(database, turn).said == (
            "done, told: it said “I drafted the email to the Harbour.” and left a card in its chat"
        )
