"""A chat named with the start of its first message cut with "…" before chats waited for the
model's name has that name taken off by the upgrade, so it reads "New chat" until the engine
names it; every other name stays."""

import shutil
from contextlib import closing
from pathlib import Path

import pytest

from atlas.store import session_titles, sessions
from atlas.store.db import MIGRATIONS, migrate, open_database

UPGRADE = "202611041600_chats_wait_for_their_name.sql"


@pytest.mark.no_database
def test_a_chat_named_with_its_cut_off_first_message_is_unnamed_after_the_upgrade(
    tmp_path: Path,
) -> None:
    before = tmp_path / "before-chat-names"
    before.mkdir()
    for migration in MIGRATIONS.glob("*.sql"):
        if migration.name < UPGRADE:
            shutil.copy(migration, before)
    named: dict[str, tuple[str, sessions.TitleSource]] = {
        "cut": ("Brief me on Acme before Thursday's renewal call…", "derived"),
        "whole": ("How is Acme doing?", "derived"),
        "model": ("Acme renewal call prep", "llm"),
        "user": ("Acme Q4…", "rep"),
    }
    with closing(open_database()) as database:
        migrate(database, before)
        for session_id, (title, source) in named.items():
            sessions.create_session(database, session_id, source="chat", model="", now=1)
            sessions.add_message(database, session_id, sessions.Message("user", title), now=1)
            sessions.set_title(database, session_id, title, source=source)
        sessions.create_session(database, "routine", source="job", model="", now=1)
        sessions.set_title(database, "routine", "Check the Acme renewal…", source="derived")
        migrate(database)

        titles = {
            session_id: (session.title, session.title_source)
            for session_id in [*named, "routine"]
            if (session := sessions.find_session(database, session_id))
        }
        waiting = session_titles.unnamed_chats(database, fewer_tries_than=1)

    assert titles == {
        "cut": (None, None),
        "whole": ("How is Acme doing?", "derived"),
        "model": ("Acme renewal call prep", "llm"),
        "user": ("Acme Q4…", "rep"),
        "routine": ("Check the Acme renewal…", "derived"),
    }
    # A whole first line is no cut-off sentence, but it is still no name the model gave.
    assert sorted(waiting) == ["cut", "whole"]
