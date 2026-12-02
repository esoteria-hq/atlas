"""A person's Touches section dates each meeting on the user's clock, and lists a meeting held on
two of the user's calendars once."""

import sqlite3
from datetime import datetime
from zoneinfo import ZoneInfo

from atlas import config
from atlas.store import rolodex_envelopes as envelopes
from atlas.store import rolodex_touches
from atlas.store.connections import save_connection
from atlas.store.rolodex_envelopes import Item
from atlas.store.rolodex_pages import Change, read, write

PRIYA = (
    "---\nkind: person\nname: Priya Shah\nhandles: [priya@northwind.com]\nupdated: 2026-10-09\n"
    "---\n\n# Priya Shah\n\nAsked for pricing.\n\nUncertainties: none.\n"
)


def _meeting(database: sqlite3.Connection, connection_id: str, item_id: str, at: float) -> None:
    envelopes.read_of(database, connection_id, "calendar", connected_at=0.0, reads_back_to=0.0)
    envelopes.read_back(
        database,
        connection_id,
        "calendar",
        [
            Item(
                "meeting",
                item_id,
                "uid-1@google.com",
                at,
                "Pricing call",
                "priya@northwind.com",
                False,
                (("priya@northwind.com", "Priya Shah", "organizer"),),
            )
        ],
        cursor=None,
        reached=0.0,
        done=True,
        now=at + 3600,
    )


def test_a_tuesday_evening_meeting_is_listed_on_tuesday(database: sqlite3.Connection) -> None:
    config.save_rep_timezone("America/Los_Angeles")
    (maya,) = database.execute("SELECT id FROM connections").fetchone()
    held = datetime(2026, 10, 6, 18, 0, tzinfo=ZoneInfo("America/Los_Angeles")).timestamp()
    _meeting(database, maya, "m-1", held)
    write([Change("people/priya-shah.md", PRIYA)], by="atlas", why="reading")

    rolodex_touches.refresh(database)

    page = read("people/priya-shah.md")
    assert page is not None
    assert "- 2026-10-06 · meeting · “Pricing call”\n" in page.text


def test_a_meeting_on_two_of_the_users_calendars_is_listed_once(
    database: sqlite3.Connection,
) -> None:
    (maya,) = database.execute("SELECT id FROM connections").fetchone()
    second = save_connection(
        database, provider="microsoft", address="maya@personal.io", name="Maya", scopes=(), now=0
    )
    held = datetime(2026, 10, 6, 15, 0, tzinfo=ZoneInfo("UTC")).timestamp()
    _meeting(database, maya, "g-1", held)
    _meeting(database, second.id, "ms-1", held)
    write([Change("people/priya-shah.md", PRIYA)], by="atlas", why="reading")

    rolodex_touches.refresh(database)

    page = read("people/priya-shah.md")
    assert page is not None
    assert page.text.endswith(
        "## Touches from mail and calendar\n\n- 2026-10-06 · meeting · “Pricing call”\n"
    )
