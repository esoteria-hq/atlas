"""An Open item's due Next check goes back to the quiet chat that opened it
(docs/adr/2026-11-16-a-due-check-on-a-chats-item-comes-back-in-that-chat.md)."""

import sqlite3
import time
from contextlib import closing

from atlas.store import (
    comebacks,
    meetings,
    next_check_authority,
    next_checks,
    observations,
    open_items,
    page_asks,
    sessions,
    tasks,
)
from atlas.store.comebacks import Comeback, Hold, WakeUp
from atlas.store.db import connect
from tests.store.work_origins import NOW, asked, run_of, saved_routine, woken

GOAL = {
    "goal_key": "harbour-hotel",
    "text": "The user is choosing between two hotels for the Lisbon trip.",
    "done_when": "A hotel is booked or the user drops it.",
    "next": "Ask which hotel to book.",
    "waiting_on": "user",
    "check_at": NOW + 3600,
}


def _opened_by(database: sqlite3.Connection, root: tasks.Task) -> open_items.Item:
    item = open_items.add(database, dict(GOAL), evidence="Asked.", task_id=root.id, now=NOW)
    next_check_authority.keep(database, item.id, root, limits=[], ends_at=None)
    found = open_items.get(database, item.id)
    assert found is not None
    return found


def _finished(database: sqlite3.Connection, task: tasks.Task) -> None:
    assert tasks.finish(database, task, "completed", now=NOW)


def test_an_item_the_users_quiet_chat_opened_comes_back_to_that_chat() -> None:
    with closing(connect()) as database:
        chat = asked(database, "Find me a hotel in Lisbon")
        item = _opened_by(database, chat)
        _finished(database, chat)

        assert comebacks.destination(database, item) == Comeback(chat.session_id)


def test_an_item_a_later_turn_of_the_chat_opened_is_the_chats_too() -> None:
    with closing(connect()) as database:
        chat = asked(database, "Find me a hotel in Lisbon")
        _finished(database, chat)
        later = _turn_in(database, chat.session_id, "Nobody wrote; Open item came due.")
        item = _opened_by(database, later)
        _finished(database, later)

        assert comebacks.destination(database, item) == Comeback(chat.session_id)


def _turn_in(database: sqlite3.Connection, session_id: str, text: str) -> tasks.Task:
    message = sessions.add_message(database, session_id, sessions.Message("user", text), now=NOW)
    return tasks.begin(
        database,
        session_id=session_id,
        message_id=message,
        instruction=text,
        trigger="chat",
        toolset="chat",
        owner="engine",
        now=NOW,
    )


def test_while_the_chats_turn_is_unfinished_the_check_is_held() -> None:
    with closing(connect()) as database:
        chat = asked(database, "Find me a hotel in Lisbon")
        item = _opened_by(database, chat)

        running = comebacks.destination(database, item)
        assert isinstance(running, Hold) and running.why

        assert tasks.finish(database, chat, "waiting", now=NOW, wait_reason="approval")
        assert isinstance(comebacks.destination(database, item), Hold)


def test_an_item_atlas_opened_itself_stays_a_wake_up_though_the_user_discussed_it() -> None:
    with closing(connect()) as database:
        wake_up = woken(database)
        item = _opened_by(database, wake_up)
        chat = asked(database, "Push the Lisbon hotel to Friday")
        next_check_authority.keep(database, item.id, chat, limits=[], ends_at=None)
        _finished(database, chat)

        assert comebacks.destination(database, item) == WakeUp()


def test_an_item_a_chat_opened_stays_the_chats_though_a_wake_up_wrote_it_later() -> None:
    with closing(connect()) as database:
        chat = asked(database, "Find me a hotel in Lisbon")
        item = _opened_by(database, chat)
        _finished(database, chat)
        next_check_authority.keep(database, item.id, woken(database), limits=[], ends_at=None)

        assert comebacks.destination(database, item) == Comeback(chat.session_id)


def test_an_item_no_work_wrote_is_atlas_s_own() -> None:
    with closing(connect()) as database:
        item = open_items.add(database, dict(GOAL), evidence="Seen.", task_id="", now=NOW)

        assert comebacks.destination(database, item) == WakeUp()


def test_compose_and_a_pages_ask_box_have_no_chat_to_come_back_to() -> None:
    with closing(connect()) as database:
        composed = asked(database, "Find me a hotel in Lisbon", trigger="compose")
        from_compose = _opened_by(database, composed)
        _finished(database, composed)
        page = asked(database, "Who runs the Lisbon hotel?")
        page_asks.bind(database, "person", "person-1", page.session_id)
        from_a_page = _opened_by(database, page)
        _finished(database, page)

        assert comebacks.destination(database, from_compose) == WakeUp()
        assert comebacks.destination(database, from_a_page) == WakeUp()


def test_a_deleted_chat_falls_back_to_a_wake_up() -> None:
    with closing(connect()) as database:
        chat = asked(database, "Find me a hotel in Lisbon")
        item = _opened_by(database, chat)
        _finished(database, chat)
        assert sessions.delete_session(database, chat.session_id, now=time.time())

        assert comebacks.destination(database, item) == WakeUp()


def test_a_routines_run_has_no_chat_to_come_back_to() -> None:
    with closing(connect()) as database:
        run = run_of(database, saved_routine(database))
        item = _opened_by(database, run)
        _finished(database, run)

        assert comebacks.destination(database, item) == WakeUp()


def test_a_meetings_ask_box_has_no_chat_to_come_back_to() -> None:
    with closing(connect()) as database:
        asking = asked(database, "What did Acme promise in this call?")
        database.execute("INSERT INTO meetings(id,snapshot) VALUES('acme-call','{}')")
        meetings.bind_chat(database, "acme-call", asking.session_id)
        item = _opened_by(database, asking)
        _finished(database, asking)

        assert comebacks.destination(database, item) == WakeUp()


def test_a_cards_discussion_has_no_chat_to_come_back_to() -> None:
    with closing(connect()) as database:
        card = woken(database)
        _finished(database, card)
        talk = asked(database, "Why did Acme's deal move?", trigger="job")
        database.execute(
            "UPDATE execution_cards SET discussion_session_id=? WHERE task_id=?",
            (talk.session_id, card.id),
        )
        item = _opened_by(database, talk)
        _finished(database, talk)

        assert comebacks.destination(database, item) == WakeUp()


def test_a_turn_ready_and_not_yet_picked_up_holds_the_check() -> None:
    with closing(connect()) as database:
        chat = asked(database, "Find me a hotel in Lisbon")
        item = _opened_by(database, chat)
        _finished(database, chat)
        typed = _turn_in(database, chat.session_id, "Does the Alfama have a bar?")
        database.execute(
            "UPDATE tasks SET status='ready',owner=NULL,lease_until=0 WHERE id=?", (typed.id,)
        )

        held = comebacks.destination(database, item)
        assert isinstance(held, Hold) and "ready" in held.why


def test_a_turn_waiting_on_a_sign_in_holds_the_check() -> None:
    with closing(connect()) as database:
        chat = asked(database, "Find me a hotel in Lisbon")
        item = _opened_by(database, chat)

        assert tasks.finish(database, chat, "waiting", now=NOW, wait_reason="sign-in")

        held = comebacks.destination(database, item)
        assert isinstance(held, Hold) and "waiting" in held.why


def test_a_check_handed_back_in_the_second_it_fired_fires_again() -> None:
    with closing(connect()) as database:
        chat = asked(database, "Find me a hotel in Lisbon")
        item = _opened_by(database, chat)
        due = NOW + 3600
        assert not observations.receive(database, next_checks.observation(item, due), due).duplicate

        comebacks.hand_back(database, [(item.id, due)], now=due)

        again = open_items.get(database, item.id)
        assert again is not None
        assert not observations.receive(
            database, next_checks.observation(again, due), due
        ).duplicate
