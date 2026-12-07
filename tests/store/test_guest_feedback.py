"""A guest's free week as the profile keeps it, and what the builder reads back as root: what the
user said in Tell us, their first reply to each ask, whether Gmail is connected and when they last
wrote."""

import sqlite3

from atlas.store import guest_feedback, sessions
from atlas.store.connections import save_connection
from atlas.store.guest_feedback import DAY, GuestWeek
from atlas.user_feedback import Said

START = 1_800_000_000.0


def wrote(
    database: sqlite3.Connection, session_id: str, words: str, at: float, *, atlas: bool = False
) -> int:
    if sessions.find_session(database, session_id) is None:
        sessions.create_session(database, session_id, source="chat", model="m", now=at)
    shown = (
        sessions.DisplayMetadata(from_atlas=True, hidden=True)
        if atlas
        else sessions.DisplayMetadata()
    )
    message = sessions.Message("user", words, display_metadata=shown)
    return sessions.add_message(database, session_id, message, now=at)


def test_the_builder_marks_the_week_once_and_again_when_the_guest_pays(
    database: sqlite3.Connection,
) -> None:
    assert guest_feedback.week(database) is None

    guest_feedback.set_week(database, started_at=START, paid_at=None)
    guest_feedback.set_week(database, started_at=START, paid_at=None)
    unpaid = guest_feedback.week(database)
    guest_feedback.set_week(database, started_at=START, paid_at=START + 3 * DAY)

    assert unpaid == GuestWeek(started_at=START, paid_at=None)
    assert guest_feedback.week(database) == GuestWeek(START, START + 3 * DAY)


def test_what_the_user_said_is_tell_us_and_their_first_reply_after_each_ask(
    database: sqlite3.Connection,
) -> None:
    wrote(database, "free-week", "hi", START + 10)
    guest_feedback.asked(database, 2, "free-week", now=START + DAY)
    wrote(database, "free-week", "[Atlas note] day 2", START + DAY, atlas=True)
    first = wrote(
        database, "free-week", "I tried the morning brief. Rules confused me.", START + DAY + 60
    )
    wrote(database, "free-week", "Also can you draft a note to Dana?", START + DAY + 90)
    guest_feedback.asked(database, 6, "free-week", now=START + 5 * DAY)
    sixth = wrote(database, "free-week", "Yes, if it reads my Outlook too", START + 5 * DAY + 5)
    told = guest_feedback.tell_us(database, "The Rolodex is great", now=START + 2 * DAY)

    assert guest_feedback.said(database) == [
        Said(
            f"day-2:{first}",
            "day-2",
            "I tried the morning brief. Rules confused me.",
            START + DAY + 60,
        ),
        Said(f"tell-us:{told}", "tell-us", "The Rolodex is great", START + 2 * DAY),
        Said(f"day-6:{sixth}", "day-6", "Yes, if it reads my Outlook too", START + 5 * DAY + 5),
    ]


def test_an_ask_nobody_answered_or_whose_chat_went_says_nothing(
    database: sqlite3.Connection,
) -> None:
    wrote(database, "free-week", "hi", START)
    guest_feedback.asked(database, 2, "free-week", now=START + DAY)
    sessions.delete_session(database, "free-week", now=START)
    guest_feedback.asked(database, 6, None, now=START + 5 * DAY)

    assert guest_feedback.said(database) == []
    assert guest_feedback.asks(database)[2].session_id is None


def test_use_says_whether_gmail_is_connected_and_when_the_user_last_wrote(
    database: sqlite3.Connection,
) -> None:
    database.execute("DELETE FROM connections")
    assert guest_feedback.use(database) == guest_feedback.GuestUse(gmail=False, last_wrote_at=None)

    wrote(database, "chat-1", "Who is Dana?", START + 3 * DAY)
    wrote(database, "chat-1", "[Atlas note] a card was decided", START + 4 * DAY, atlas=True)
    save_connection(
        database,
        provider="google",
        address="maya@northwind.io",
        name="Maya",
        scopes=("https://www.googleapis.com/auth/gmail.modify",),
        now=START,
    )

    assert guest_feedback.use(database) == guest_feedback.GuestUse(
        gmail=True, last_wrote_at=START + 3 * DAY
    )
