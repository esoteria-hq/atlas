"""After the migration a stored model text equal to its message's content is gone, so the model
is sent the content; a model text that differs, and what every message shows, are kept."""

from contextlib import closing

from atlas.store import db
from atlas.store.sessions import active_messages, create_session

MIGRATION = db.MIGRATIONS / "202611051700_model_text_stored_once.sql"

ROWS = [
    ("tool", '{"rows": 3}', '{"rows": 3}'),
    ("user", "Call Dana", "Call Dana\n\n[Now: Friday 15:00]"),
    ("user", "Then Globex", "Then Globex"),
    ("user", "Then globex", "Then Globex"),
    ("assistant", "Done.", None),
]


def _after_migrating(times: int) -> list[tuple[str, str | None]]:
    session_id = f"migrated-{times}"
    with closing(db.connect()) as connection:
        create_session(connection, session_id, source="chat", model="gpt-6-luna", now=1.0)
        for at, (role, content, model_text) in enumerate(ROWS):
            connection.execute(
                "INSERT INTO messages (session_id, role, content, api_content, tool_call_id,"
                " created_at) VALUES (?, ?, ?, ?, ?, ?)",
                (session_id, role, content, model_text, "call" if role == "tool" else None, at),
            )
        connection.commit()
        for _ in range(times):
            connection.executescript(MIGRATION.read_text())
        return [(m.content, m.api_content) for m in active_messages(connection, session_id)]


def test_a_model_text_equal_to_its_content_goes_and_one_that_differs_stays() -> None:
    assert _after_migrating(1) == [
        ('{"rows": 3}', None),
        ("Call Dana", "Call Dana\n\n[Now: Friday 15:00]"),
        ("Then Globex", None),
        ("Then globex", "Then Globex"),
        ("Done.", None),
    ]


def test_running_the_migration_twice_ends_as_running_it_once() -> None:
    assert _after_migrating(2) == _after_migrating(1)
