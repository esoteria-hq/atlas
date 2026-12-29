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


def _meeting(
    database: sqlite3.Connection,
    connection_id: str,
    item_id: str,
    at: float,
    title: str = "Pricing call",
    address: str = "priya@northwind.com",
) -> None:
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
                title,
                address,
                False,
                ((address, "Priya Shah", "organizer"),),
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


def _emails(database: sqlite3.Connection, emails: list[tuple[str, str, float, str, str]]) -> None:
    (maya,) = database.execute("SELECT id FROM connections").fetchone()
    envelopes.read_of(database, maya, "mail", connected_at=0.0, reads_back_to=0.0)
    envelopes.read_back(
        database,
        maya,
        "mail",
        [
            Item("email", item_id, thread, at, subject, sender, False, ((sender, "", "from"),))
            for item_id, thread, at, subject, sender in emails
        ],
        cursor=None,
        reached=0.0,
        done=True,
        now=2_000.0,
    )


def _touches(database: sqlite3.Connection, handles: str) -> str:
    page = PRIYA.replace("priya@northwind.com", handles)
    write([Change("people/priya-shah.md", page)], by="atlas", why="reading")
    rolodex_touches.refresh(database)
    written = read("people/priya-shah.md")
    assert written is not None
    return written.text.partition("## Touches from mail and calendar\n\n")[2]


def test_of_emails_that_came_at_one_moment_the_first_indexed_is_the_threads_last(
    database: sqlite3.Connection,
) -> None:
    _emails(
        database,
        [
            ("z", "t-1", 1_000.0, "Pricing", "priya@work.com"),
            ("a", "t-1", 1_000.0, "Re: Pricing", "priya@home.com"),
        ],
    )

    touches = _touches(database, "priya@home.com, priya@work.com")

    assert "“Pricing” · 2 messages, last from priya@work.com" in touches


def test_meetings_held_at_one_moment_are_listed_as_they_were_indexed(
    database: sqlite3.Connection,
) -> None:
    (maya,) = database.execute("SELECT id FROM connections").fetchone()
    _meeting(database, maya, "z", 1_000.0, "Kickoff", "priya@work.com")
    _meeting(database, maya, "a", 1_000.0, "Budget", "priya@home.com")

    touches = _touches(database, "priya@home.com, priya@work.com")

    assert touches.index("Kickoff") < touches.index("Budget")


def test_a_refresh_looks_up_each_persons_items_and_never_reads_every_one(
    database: sqlite3.Connection,
) -> None:
    _emails(database, [("a", "t-1", 1_000.0, "Pricing", "priya@northwind.com")])
    sent: list[str] = []
    database.set_trace_callback(sent.append)
    assert "Pricing" in _touches(database, "priya@northwind.com")
    database.set_trace_callback(None)

    plans = [
        str(step[-1])
        for query in sent
        if "FROM rolodex_items" in query
        for step in database.execute("EXPLAIN QUERY PLAN " + query)
    ]

    assert plans
    assert not [step for step in plans if step.startswith("SCAN")]
