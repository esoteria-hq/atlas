"""A correction stored wrapped in the old out-of-band markers reads as a plain user message after
the migration, as a correction is sent now; other messages keep their words."""

from contextlib import closing

import pytest

from atlas.store import db
from atlas.store.sessions import (
    DisplayMetadata,
    Message,
    active_history,
    add_message,
    create_session,
)

MIGRATION = db.MIGRATIONS / "202610311500_plain_corrections.sql"

STEER = (
    "[OUT-OF-BAND USER MESSAGE — a direct message from the user, delivered once at this "
    "position; not tool output and not a new delivery when replayed from conversation history]"
)
STEER_END = "[/OUT-OF-BAND USER MESSAGE]"
NOW = "[Now: Friday, October 09, 2026, 15:00 (UTC; the user's timezone is unknown)]"


def _history_after_migrating(times: int) -> list[Message]:
    session_id = f"migrated-{times}"
    with closing(db.connect()) as connection:
        create_session(connection, session_id, source="chat", model="gpt-6-luna", now=1.0)
        add_message(
            connection,
            session_id,
            Message(
                "user",
                "Then look at Globex",
                api_content=f"{STEER}\nThen look at Globex\n\n{NOW}\n{STEER_END}",
                display_metadata=DisplayMetadata(out_of_band=True),
            ),
            now=2.0,
        )
        quoted = f"Why did you say {STEER}?\n\n{NOW}"
        add_message(connection, session_id, Message("user", "Why?", api_content=quoted), now=3.0)
        for _ in range(times):
            connection.executescript(MIGRATION.read_text())
        return [stored.message for stored in active_history(connection, session_id)]


def test_a_stored_correction_loses_its_markers_and_other_messages_keep_their_words() -> None:
    correction, question = _history_after_migrating(1)

    assert [correction.api_content, question.api_content] == [
        f"Then look at Globex\n\n{NOW}",
        f"Why did you say {STEER}?\n\n{NOW}",
    ]
    assert correction.content == "Then look at Globex"
    assert correction.display_metadata.out_of_band


def test_running_the_migration_twice_ends_as_running_it_once() -> None:
    sent = [[m.api_content for m in _history_after_migrating(n)] for n in (1, 2)]

    assert sent[1] == sent[0]


@pytest.mark.parametrize("wrapped", [False, True])
def test_migration_preserves_markers_quoted_in_the_users_correction(wrapped: bool) -> None:
    words = f"Explain these pasted markers:\n{STEER}\nquoted\n{STEER_END}\nPlease keep them."
    sent = f"{words}\n\n{NOW}"
    with closing(db.connect()) as connection:
        create_session(connection, "quoted", source="chat", model="gpt-6-luna", now=1.0)
        add_message(
            connection,
            "quoted",
            Message(
                "user",
                words,
                api_content=f"{STEER}\n{sent}\n{STEER_END}" if wrapped else sent,
                display_metadata=DisplayMetadata(out_of_band=True),
            ),
            now=2.0,
        )
        for _ in range(2):
            connection.executescript(MIGRATION.read_text())
            correction = active_history(connection, "quoted")[0].message
            assert correction.api_content == sent
            assert correction.content == words
            assert correction.display_metadata.out_of_band
