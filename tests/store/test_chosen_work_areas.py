"""How a chat got its work area (`sessions.area_from`): a profile upgrading to
202612061500_chosen_work_areas.sql keeps each chat's area with no record of how, which reads as
not the user's choice; the user's start from an area page and Atlas's own placing each record
who chose, with the area and only then; a Subagent's work reads its chat's choice; and the column
holds only the two who."""

import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from atlas.store import chat_areas, tasks
from atlas.store.db import MIGRATIONS, connect, migrate, open_database
from atlas.store.sessions import Message, add_message, create_session

CHANGE = "202612061500_chosen_work_areas.sql"


def _chat(database: sqlite3.Connection, session_id: str, *, parent: str | None = None) -> str:
    """A chat's session with one turn's task, or a Subagent's under the task `parent`; the
    task's id."""
    create_session(database, session_id, source="chat", model="gpt-6-luna", now=0)
    message_id = add_message(database, session_id, Message("user", "Chase Acme"), now=0)
    return tasks.begin(
        database,
        session_id=session_id,
        message_id=message_id,
        instruction="Chase Acme",
        trigger="chat",
        toolset="chat",
        owner="test",
        now=0,
        parent_id=parent,
    ).id


def _area_from(database: sqlite3.Connection, session_id: str) -> object:
    return database.execute(
        "SELECT area_from FROM sessions WHERE id = ?", (session_id,)
    ).fetchone()[0]


@pytest.mark.no_database
def test_an_upgraded_profile_keeps_its_chats_areas_with_no_record_of_who_chose(
    tmp_path: Path,
) -> None:
    old = tmp_path / "old-migrations"
    old.mkdir()
    for source in MIGRATIONS.iterdir():
        if source.is_file() and source.name != CHANGE:
            (old / source.name).write_bytes(source.read_bytes())
    with closing(open_database()) as database:
        migrate(database, old)
        _chat(database, "before")
        database.execute("UPDATE sessions SET area = 'finance' WHERE id = 'before'")
        database.commit()

        assert migrate(database) == [CHANGE]

        assert chat_areas.area_of(database, "before") == "finance"
        assert _area_from(database, "before") is None
        assert chat_areas.chosen_area(database, "before") is None


def test_the_user_or_atlas_is_recorded_with_the_area_and_only_then() -> None:
    with closing(connect()) as database:
        _chat(database, "from-finance")
        _chat(database, "placed")
        _chat(database, "home")

        chat_areas.started_from(database, "from-finance", area="finance", starter=None)
        chat_areas.place(database, "from-finance", "sales")
        chat_areas.place(database, "placed", "sales")
        chat_areas.started_from(database, "placed", area="finance", starter=None)
        chat_areas.started_from(database, "home", area=None, starter="prospecting")

        assert [_area_from(database, chat) for chat in ("from-finance", "placed", "home")] == [
            "user",
            "atlas",
            None,
        ]
        assert chat_areas.chosen_area(database, "from-finance") == "finance"
        assert chat_areas.chosen_area(database, "placed") is None
        assert chat_areas.chosen_area(database, "home") is None


def test_a_subagents_work_reads_its_chats_choice() -> None:
    with closing(connect()) as database:
        turn = _chat(database, "chat")
        helper = _chat(database, "helper", parent=turn)
        _chat(database, "helper-of-helper", parent=helper)
        chat_areas.started_from(database, "chat", area="marketing", starter=None)

        assert chat_areas.chosen_area(database, "helper-of-helper") == "marketing"


def test_anyone_else_choosing_is_refused() -> None:
    with closing(connect()) as database:
        _chat(database, "chat")
        with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
            database.execute("UPDATE sessions SET area_from = 'routine' WHERE id = 'chat'")
