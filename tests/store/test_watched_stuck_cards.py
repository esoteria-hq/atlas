"""Watched stuck cards keep at most one open card per key and record when one settled."""

from contextlib import closing

from atlas.store import db, sessions, tasks, watched_stuck_cards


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
