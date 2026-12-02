"""The user's word on Atlas writing first (GLOSSARY: Writing first): outside the hours they gave,
every notice Atlas raises without the user in the turn (a card of its own work, a routine's, an
Open item's check, a card it posts by itself in a chat) waits until the hours open, while what
they asked for still notifies at once; nothing is held before their time zone is known; their
number of notifications a day replaces the default."""

import sqlite3
import time as pytime
import uuid
from collections.abc import Callable
from contextlib import closing
from datetime import UTC, datetime, time

import pytest

from atlas import bringing, config, paths
from atlas.config_proactivity import Hours, WritingFirst
from atlas.store import notifications, sessions, tasks, watched_stuck_cards
from atlas.store.db import MIGRATIONS, connect
from tests.store.test_notification_limit import NOW, rang
from tests.store.test_notifications import card_work
from tests.store.work_origins import asked, run_of, saved_routine, scheduled_from

DAY = datetime(2026, 11, 9, tzinfo=UTC)


def at(hour: int, minute: int = 0) -> float:
    return DAY.replace(hour=hour, minute=minute).timestamp()


def from_nine() -> None:
    config.save_rep_timezone("UTC")
    config.save_writing_first(WritingFirst(hours=Hours(start=time(9), end=time(20))))


def _waiting(card: bool, now: float) -> str:
    with closing(connect()) as database:
        work = card_work(database, card=card)
        tasks.finish(database, work, "waiting", now=now, wait_reason="answer")
        return work.id


def _claimed(now: float) -> list[str]:
    with closing(connect()) as database:
        return [
            str(notice["task_id"]) for notice in notifications.claim(database, "mac", None, now)
        ]


def test_before_the_users_hours_a_card_atlas_brought_waits_to_notify_until_they_open() -> None:
    from_nine()
    card = _waiting(card=True, now=at(7, 30))

    assert _claimed(at(7, 35)) == []
    assert _claimed(at(8, 59)) == []
    assert _claimed(at(9)) == [card]


def test_after_the_users_hours_a_card_waits_for_the_next_morning() -> None:
    from_nine()
    card = _waiting(card=True, now=at(21))

    assert _claimed(at(23, 30)) == []
    assert _claimed(at(9) + 86400) == [card]


def test_the_users_own_chat_still_notifies_outside_their_hours() -> None:
    from_nine()
    chat = _waiting(card=False, now=at(7, 30))

    assert _claimed(at(7, 35)) == [chat]


def test_hours_past_midnight_hold_through_it() -> None:
    config.save_rep_timezone("UTC")
    config.save_writing_first(WritingFirst(hours=Hours(start=time(22), end=time(6))))
    card = _waiting(card=True, now=at(12))

    assert _claimed(at(12, 5)) == []
    assert _claimed(at(23)) == [card]


def _asks(make: Callable[[sqlite3.Connection], tasks.Task], now: float) -> str:
    """Work `make` starts, waiting on the user's answer from `now`, its card told so."""
    with closing(connect()) as database:
        work = make(database)
        tasks.finish(database, work, "waiting", now=now, wait_reason="answer")
        notifications.tell(database, work.id, "question", now)
        database.commit()
        return work.id


def test_a_routines_stuck_card_waits_for_the_users_hours() -> None:
    # The morning brief runs at 06:00; failing, its stuck card must not ring before 9.
    from_nine()
    with closing(connect()) as database:
        run = run_of(database, saved_routine(database)).id
        watched_stuck_cards.stick(
            database, run, watched_stuck_cards.TRY_AGAIN, "Atlas couldn't finish it.", at(6)
        )

    assert _claimed(at(6, 5)) == []
    assert _claimed(at(9)) == [run]


def test_a_check_carrying_on_the_users_task_waits_for_their_hours() -> None:
    from_nine()

    def check(database: sqlite3.Connection) -> tasks.Task:
        request = asked(database, "Update the CRM when the contract arrives")
        return run_of(database, scheduled_from(database, request), check=True)

    run = _asks(check, at(7))

    assert _claimed(at(7, 5)) == []
    assert _claimed(at(9)) == [run]


def test_a_card_atlas_posts_by_itself_in_a_chat_waits_for_the_users_hours() -> None:
    # A mailbox renewal quote, posted a week before the mailboxes end.
    from_nine()
    with closing(connect()) as database:
        chat = card_work(database, card=False)
        database.execute(
            "INSERT INTO approvals (id, session_id, tool_call_id, account, kind, payload, summary,"
            " status, created_at) VALUES ('quote', ?, 'call-quote', 'atlas', 'email.send', '{}',"
            " 'Renew', 'pending', 1.0)",
            (chat.session_id,),
        )
        notifications.card_posted(database, chat.id, chat.session_id, "quote", "Renew", at(7))

    assert _claimed(at(7, 5)) == []
    assert _claimed(at(9)) == [chat.id]


def test_the_users_own_request_on_a_card_still_notifies_outside_their_hours() -> None:
    from_nine()

    def theirs(database: sqlite3.Connection) -> tasks.Task:
        request = asked(database, "Draft the renewal for Acme")
        database.execute(
            "INSERT INTO execution_cards(task_id,routine_id,title,scheduled_at,origin_kind,"
            "origin_id) VALUES(?,NULL,'Renewal',1,'rep','')",
            (request.id,),
        )
        return request

    work = _asks(theirs, at(7))

    assert _claimed(at(7, 5)) == [work]


def test_the_users_ask_in_a_card_atlas_brought_still_notifies_outside_their_hours() -> None:
    # At 21:00 the user opens the discussion of a card from Atlas's own work, asks "send it to
    # Dana" and leaves: the discussion's work waits on them, and that is their own request.
    from_nine()
    with closing(connect()) as database:
        card = card_work(database, card=True)
        tasks.finish(database, card, "completed", now=1)
        ask = _asked_in_its_discussion(database, card, now=at(21))
        tasks.finish(database, ask, "waiting", now=at(21), wait_reason="answer")
        database.commit()

    assert _claimed(at(21, 5)) == [card.id]


def test_the_users_ask_in_a_card_atlas_brought_is_not_counted_against_their_number() -> None:
    # "Stop pinging me" took the number to 0: the user's own ask still notifies, at once.
    config.save_writing_first(WritingFirst(notifications_a_day=0))
    with closing(connect()) as database:
        card = card_work(database, card=True)
        tasks.finish(database, card, "completed", now=1)
        ask = _asked_in_its_discussion(database, card, now=at(12))
        tasks.finish(database, ask, "waiting", now=at(12), wait_reason="answer")
        database.commit()

    assert _claimed(at(12)) == [card.id]


def _asked_in_its_discussion(
    database: sqlite3.Connection, card: tasks.Task, now: float
) -> tasks.Task:
    """The user's ask in the discussion of `card`, recorded as the engine records one."""
    discussion = uuid.uuid4().hex
    sessions.create_session(database, discussion, source="chat", model="m", now=1)
    message = sessions.add_message(
        database, discussion, sessions.Message("user", "Send it to Dana"), now=now
    )
    ask = tasks.begin(
        database,
        session_id=discussion,
        message_id=message,
        instruction="Send it to Dana",
        trigger="job",
        toolset="discussion",
        owner="runner",
        now=now,
    )
    database.execute(
        "UPDATE execution_cards SET discussion_session_id=? WHERE task_id=?", (discussion, card.id)
    )
    database.execute("INSERT INTO execution_followups VALUES(?,?)", (ask.id, card.id))
    database.commit()
    return ask


def test_notices_made_before_the_hours_existed_wait_as_new_ones_would() -> None:
    # Undelivered when the engine upgrades: a card of Atlas's own work, a card the user asked
    # for, and the user's ask in the discussion of a card Atlas brought.
    with closing(connect()) as database:
        own, theirs, discussed = (card_work(database, card=True) for _ in range(3))
        database.execute(
            "UPDATE execution_cards SET origin_kind='rep' WHERE task_id=?", (theirs.id,)
        )
        ask = _asked_in_its_discussion(database, discussed, now=1)
        database.execute("ALTER TABLE task_notifications DROP COLUMN writes_first")
        for card, session in (
            (own, own.session_id),
            (theirs, theirs.session_id),
            (discussed, ask.session_id),
        ):
            database.execute(
                "INSERT INTO task_notifications(id,task_id,session_id,kind,heading,created_at) "
                "VALUES(?,?,?,'question','Pricing',1)",
                (card.id, card.id, session),
            )
        database.commit()
        database.executescript(
            (MIGRATIONS / "202611092000_notices_that_write_first.sql").read_text()
        )

        waits = dict(database.execute("SELECT task_id,writes_first FROM task_notifications"))

    assert waits == {own.id: 1, theirs.id: 0, discussed.id: 0}


def test_hours_hand_edited_to_start_and_end_together_hold_nothing(
    caplog: pytest.LogCaptureFixture,
) -> None:
    # A bad saved value must not keep every notice from the user: it counts as any hour.
    config.save_rep_timezone("UTC")
    config.save_line(
        "writing_first", '{"hours": {"start": "09:00", "end": "09:00"}, "notifications_a_day": 2}'
    )
    card = _waiting(card=True, now=at(3))

    assert _claimed(at(3, 5)) == [card]
    assert bringing.notifications_a_day() == 2
    assert "writing_first" in caplog.text


def test_nothing_is_held_before_the_users_time_zone_is_known(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The engine's own clock (UTC on the server) is someone else's day: hold nothing until the
    # user's zone is saved, as the Rounds wait for it.
    monkeypatch.setenv("TZ", "UTC")
    pytime.tzset()
    config.save_writing_first(WritingFirst(hours=Hours(start=time(9), end=time(20))))
    card = _waiting(card=True, now=at(3))

    assert _claimed(at(3, 5)) == [card]


def test_the_users_number_of_notifications_a_day_replaces_the_default() -> None:
    paths.config_file().write_text("proactivity:\n  daily_notifications: 10\n")
    config.save_writing_first(WritingFirst(notifications_a_day=2))
    cards = rang(2)

    with closing(connect()) as database:
        assert not notifications.may_ring(database, cards[0], NOW)
    assert bringing.notifications_a_day() == 2
    # The developer's block is as it was.
    assert config.proactivity_settings().daily_notifications == 10


def test_the_level_sets_the_number_a_day_only_when_the_user_gave_none() -> None:
    assert bringing.level() == "balanced"
    assert bringing.notifications_a_day() == 10

    bringing.save_level("quiet")
    assert (bringing.level(), bringing.notifications_a_day()) == ("quiet", 3)
    bringing.save_level("eager")
    assert bringing.notifications_a_day() == 20

    config.save_writing_first(WritingFirst(notifications_a_day=5))
    assert bringing.notifications_a_day() == 5


def test_balanced_keeps_the_developers_number_and_a_bad_level_reads_as_balanced(
    caplog: pytest.LogCaptureFixture,
) -> None:
    paths.config_file().write_text("proactivity:\n  daily_notifications: 7\nbringing: loud\n")

    assert bringing.level() == "balanced"
    assert bringing.notifications_a_day() == 7
    assert "bringing" in caplog.text
