"""Watched stuck cards keep at most one open card per key and record when one settled."""

from contextlib import closing
from typing import Any

import pytest

from atlas.store import db, sessions, stuck_cards, tasks, watched_stuck_cards


def _task(database: db.sqlite3.Connection, session_id: str, now: float) -> str:
    sessions.create_session(database, session_id, source="event", model="", now=now)
    message_id = sessions.add_message(
        database, session_id, sessions.Message("user", "Stuck"), now=now
    )
    return tasks.begin(
        database,
        session_id=session_id,
        message_id=message_id,
        instruction="Stuck",
        trigger="event",
        toolset="proactive",
        owner="atlas",
        now=now,
    ).id


def test_opened_does_not_duplicate_or_overwrite_an_existing_open_card() -> None:
    with closing(db.connect()) as database:
        first = _task(database, "s-first", 100.0)
        second = _task(database, "s-second", 101.0)
        watched_stuck_cards.opened(
            database,
            "calendar",
            first,
            title="Meeting briefs need your calendar",
            text="Connect your calendar.",
            origin_id="calendar",
            fix="connect",
            connector="google",
            now=100.0,
        )
        watched_stuck_cards.opened(
            database,
            "calendar",
            second,
            title="Meeting briefs need your calendar",
            text="Connect your calendar again.",
            origin_id="calendar",
            fix="connect",
            connector="google",
            now=101.0,
        )

        assert watched_stuck_cards.open_task(database, "calendar") == first
        cards = database.execute(
            "SELECT task_id FROM execution_cards WHERE origin_kind='connection' AND origin_id=?",
            ("calendar",),
        ).fetchall()
        assert cards == [(first,)]
        reason = database.execute(
            "SELECT reason FROM stuck_cards WHERE task_id=?", (first,)
        ).fetchone()
        assert reason == ("Connect your calendar again.",)


def test_adopt_open_relinks_an_untracked_open_connection_stuck_card() -> None:
    with closing(db.connect()) as database:
        existing = _task(database, "s-existing", 100.0)
        watched_stuck_cards.opened(
            database,
            "calendar",
            existing,
            title="Meeting briefs need your calendar",
            text="Connect your calendar.",
            origin_id="calendar",
            fix="connect",
            connector="google",
            now=100.0,
        )
        database.execute("DELETE FROM watched_stuck_cards WHERE key='calendar'")

        assert watched_stuck_cards.open_task(database, "calendar") is None
        adopted = watched_stuck_cards.adopt_open(database, "calendar", "calendar", 110.0)
        assert adopted == existing
        assert watched_stuck_cards.open_task(database, "calendar") == existing


def test_last_settled_at_returns_timestamp_of_settled_card() -> None:
    with closing(db.connect()) as database:
        assert watched_stuck_cards.last_settled_at(database, "calendar") is None
        card = _task(database, "s-cal", 100.0)
        watched_stuck_cards.opened(
            database,
            "calendar",
            card,
            title="Meeting briefs need your calendar",
            text="Connect your calendar.",
            origin_id="calendar",
            fix="connect",
            connector="google",
            now=100.0,
        )
        assert watched_stuck_cards.last_settled_at(database, "calendar") is None
        watched_stuck_cards.settle(database, "calendar", 250.0)
        assert watched_stuck_cards.last_settled_at(database, "calendar") == 250.0


@pytest.mark.parametrize(
    "marked_since",
    [
        {"reason": "Another reason."},
        "UPDATE stuck_cards SET fix='take_over'",
        {"connector": "microsoft"},
        {"by": "helper"},
        {"said": True},
        "UPDATE execution_cards SET title='Another title'",
        "UPDATE tasks SET result='Another result'",
        "DELETE FROM stuck_cards",
    ],
)
def test_a_card_is_reworded_only_when_something_it_says_changed(
    marked_since: dict[str, Any] | str,
) -> None:
    says: dict[str, Any] = {
        "title": "Google stopped letting Atlas in",
        "text": "Connect it again.",
        "fix": "connect",
        "connector": "google",
    }
    with closing(db.connect()) as database:
        card = _task(database, "s-card", 100.0)
        watched_stuck_cards.opened(database, "connection:g", card, origin_id="g", now=100.0, **says)

        def row() -> tuple[Any, ...]:
            return database.execute(
                "SELECT c.title,s.stuck_task_id,s.reason,s.fix,s.connector,s.said,s.stuck_at,"
                "t.result FROM execution_cards c JOIN stuck_cards s ON s.task_id=c.task_id "
                "JOIN tasks t ON t.id=c.task_id WHERE c.task_id=?",
                (card,),
            ).fetchone()

        first, writes = row(), database.total_changes
        watched_stuck_cards.reword(database, card, now=200.0, **says)
        assert (row(), database.total_changes) == (first, writes)

        if isinstance(marked_since, str):
            database.execute(marked_since)
        else:
            marks = {"reason": says["text"], "fix": says["fix"], "connector": says["connector"]}
            stuck_cards.mark(database, card, now=150.0, **{**marks, **marked_since})
        watched_stuck_cards.reword(database, card, now=200.0, **says)
        assert row() == (*first[:6], 200.0, first[7])


def test_a_card_fixed_by_try_again_ignores_the_connector_when_it_compares() -> None:
    with closing(db.connect()) as database:
        card = _task(database, "s-card", 100.0)
        says: dict[str, Any] = {
            "title": "Atlas stopped watching Gmail",
            "text": "Gmail isn't answering.",
            "fix": "try_again",
            "connector": "google",
        }
        watched_stuck_cards.opened(database, "connection:g", card, origin_id="g", now=100.0, **says)
        writes = database.total_changes
        watched_stuck_cards.reword(database, card, now=200.0, **says)
        assert database.total_changes == writes
