"""A card whose send ended unknown puts the chat turn that proposed it back to waiting on the
user's "did it go through?" only while that turn is still the chat's current one. Once a newer
turn came, the older turn stays finished (resuming it would run an old turn after a newer one)
and the unknown outcome reaches the user through the card itself and the chat's next turn."""

import sqlite3
from contextlib import closing

from atlas.store import action_reviews, approvals, sessions, tasks
from atlas.store.db import connect
from tests.store.work_origins import NOW, asked


def _sending_card(database: sqlite3.Connection, turn: tasks.Task) -> approvals.Card:
    card = approvals.create_card(
        database,
        session_id=turn.session_id,
        tool_call_id="call-1",
        connection_id=None,
        account="user@acme.com",
        kind="email.send",
        payload={"to": ["priya@acme.com"], "subject": "Hi", "body": "Hi"},
        summary="Email to priya@acme.com: Hi",
        now=NOW,
    )
    database.execute(
        "INSERT INTO action_reviews VALUES (?,?,?)", (card.id, turn.id, '["Email Priya hi"]')
    )
    sending = approvals.start_sending(database, card.id, card.payload, now=NOW, by="pressed")
    assert sending is not None
    return sending


def _completed(database: sqlite3.Connection, turn: tasks.Task) -> None:
    database.execute(
        "UPDATE tasks SET status='completed',owner=NULL,lease_until=0 WHERE id=?", (turn.id,)
    )


def _newer_turn(database: sqlite3.Connection, session_id: str) -> tasks.Task:
    message = sessions.add_message(
        database, session_id, sessions.Message("user", "And Raj?"), now=NOW + 60
    )
    return tasks.begin(
        database,
        session_id=session_id,
        message_id=message,
        instruction="And Raj?",
        trigger="chat",
        toolset="chat",
        owner="engine",
        now=NOW + 60,
    )


def test_the_current_turn_waits_on_the_users_word_about_its_unknown_card() -> None:
    with closing(connect()) as database:
        turn = asked(database, "Email Priya hi")
        card = _sending_card(database, turn)
        _completed(database, turn)

        approvals.finish(database, card.id, "unknown", problem="The mail service went quiet.")
        action_reviews.settle(database, card.id, now=NOW + 30)

        again = tasks.find(database, turn.id)
        assert again is not None
        assert (again.status, again.wait_reason) == ("waiting", "reconciliation")


def test_an_older_turn_stays_finished_and_its_unknown_card_reaches_the_next_turn() -> None:
    with closing(connect()) as database:
        turn = asked(database, "Email Priya hi")
        card = _sending_card(database, turn)
        _completed(database, turn)
        newer = _newer_turn(database, turn.session_id)

        approvals.finish(database, card.id, "unknown", problem="The mail service went quiet.")
        action_reviews.settle(database, card.id, now=NOW + 90)

        older = tasks.find(database, turn.id)
        current = tasks.current(database, turn.session_id)
        assert older is not None and older.status == "completed"
        assert current is not None and current.id == newer.id
        assert current.status == "running"
        heard = approvals.take_outcomes(database, turn.session_id, now=NOW + 120)
        assert [(each.id, each.status) for each in heard] == [(card.id, "unknown")]
