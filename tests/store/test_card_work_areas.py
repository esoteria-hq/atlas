"""A card's own work area (`approvals.area`): a profile upgrading to
202612061400_card_work_areas.sql keeps its cards, each with no area of its own, so each still reads
its chat's (`card_views`); a card's area is set once; and the column holds only the five areas."""

import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from atlas.store import approvals, chat_areas
from atlas.store.chat_lifecycles import CARD_WORK_AREAS
from atlas.store.db import MIGRATIONS, connect, migrate, open_database
from atlas.store.sessions import create_session

CHANGE = "202612061400_card_work_areas.sql"


def _card(database: sqlite3.Connection, card_id: str, session_id: str) -> None:
    database.execute(
        "INSERT INTO approvals (id, session_id, tool_call_id, connection_id, account, kind,"
        " payload, summary, created_at) VALUES (?, ?, ?, NULL, 'dana@northwind.io',"
        " 'email.send', '{}', 'Reply', 0)",
        (card_id, session_id, card_id),
    )


@pytest.mark.no_database
def test_an_upgraded_profile_keeps_its_cards_each_reading_its_chats_area(tmp_path: Path) -> None:
    old = tmp_path / "old-migrations"
    old.mkdir()
    skip = {
        CHANGE,
        "202612100700_screen_control_lease.sql",
        "202612101830_retire_stackless.sql",
    }
    for source in MIGRATIONS.iterdir():
        if source.is_file() and source.name not in skip:
            (old / source.name).write_bytes(source.read_bytes())
    with closing(open_database()) as database:
        migrate(database, old)
        create_session(database, "chat", source="chat", model="gpt-6-luna", now=0)
        chat_areas.started_from(database, "chat", area="sales", starter=None)
        _card(database, "before", "chat")
        database.commit()

        assert CHANGE in migrate(database)

        card = approvals.find_card(database, "before")
        assert card is not None and card.area is None
        assert chat_areas.area_of(database, "chat") == "sales"


def test_a_cards_area_is_set_once() -> None:
    with closing(connect()) as database:
        create_session(database, "chat", source="chat", model="gpt-6-luna", now=0)
        _card(database, "memo", "chat")

        assert CARD_WORK_AREAS.move(database, "memo", "finance", sources=("unset",))
        assert not CARD_WORK_AREAS.move(database, "memo", "sales", sources=("unset",))
        card = approvals.find_card(database, "memo")
        assert card is not None and card.area == "finance"


def test_an_area_outside_the_five_is_refused() -> None:
    with closing(connect()) as database:
        create_session(database, "chat", source="chat", model="gpt-6-luna", now=0)
        _card(database, "memo", "chat")
        with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
            database.execute("UPDATE approvals SET area='legal' WHERE id='memo'")
