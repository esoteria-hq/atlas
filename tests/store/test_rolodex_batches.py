"""A reading's batch settles everyone its `not kept` and `own` headings name, however the model
wrote the address; the user's own plus-addressed mail names no one to read; and a batch dates each
meeting on the user's clock, once however many of the user's calendars hold it, saying how many of
its invitations a guest never answered."""

import sqlite3
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from atlas import config
from atlas.api import rolodex_batches as batches
from atlas.store import rolodex_envelopes as envelopes
from atlas.store import rolodex_to_read as to_read
from atlas.store.connections import save_connection
from atlas.store.rolodex_envelopes import Item
from atlas.store.rolodex_pages import LOG, Change, ensure_folder, read, write


def _kept(database: sqlite3.Connection, connection_id: str, items: list[Item]) -> None:
    for part in ("mail", "calendar"):
        envelopes.read_of(database, connection_id, part, connected_at=0.0, reads_back_to=0.0)
    envelopes.read_back(
        database, connection_id, "mail", items, cursor=None, reached=0.0, done=True, now=3_000.0
    )


def _email(n: int, sender: str, name: str) -> Item:
    return Item(
        "email", f"m-{n}", f"t-{n}", 1_000.0 + n, "Hello", sender, False, ((sender, name, "from"),)
    )


def _maya(database: sqlite3.Connection) -> str:
    return str(database.execute("SELECT id FROM connections").fetchone()[0])


@pytest.mark.parametrize(
    "what",
    [
        "**priya@northwind.com**: a vendor",
        "[priya@northwind.com](mailto:priya@northwind.com): a vendor",
        "mailto:priya@northwind.com: a vendor",
        "priya@northwind.com.: a vendor",
        "Priya Shah, VP Sales: priya@northwind.com: a vendor",
        "raj@northwind.com, priya@northwind.com: both from a help desk",
        "raj@northwind.com and priya@northwind.com: both from a help desk",
    ],
)
def test_a_not_kept_heading_settles_the_people_it_names_however_written(
    database: sqlite3.Connection, what: str
) -> None:
    _kept(
        database,
        _maya(database),
        [
            _email(1, "priya@northwind.com", "Priya Shah"),
            _email(2, "raj@northwind.com", "Raj"),
            _email(3, "tom@acme.com", "Tom"),
        ],
    )
    ensure_folder()
    batches.give(database, "reading-1", batches.next_batch(database))
    log = read(LOG)
    assert log is not None
    heading = f"## [2026-10-09 03:00] not kept | {what}\n"
    write([Change(LOG, log.text + heading, log.version)], by="atlas", why="reading")

    batches.settle_ended(database)

    outcomes = dict(database.execute("SELECT address, outcome FROM rolodex_to_read").fetchall())
    assert outcomes["priya@northwind.com"] == "not_kept"
    assert outcomes["tom@acme.com"] is None
    assert outcomes["raj@northwind.com"] == ("not_kept" if "raj" in what else None)


def test_the_users_plus_address_is_no_one_to_read(database: sqlite3.Connection) -> None:
    """Mail the user sent themselves at a +tag of their own address."""
    note = Item(
        "email",
        "m-1",
        "t-1",
        1_000.0,
        "Note to self",
        "maya@northwind.io",
        True,
        (("maya+todo@northwind.io", "Maya", "to"),),
    )
    _kept(database, _maya(database), [note])

    assert to_read.next_batch(database, people=10, threads=10) == []


def test_a_batch_dates_a_meeting_on_the_users_clock_once_for_both_calendars(
    database: sqlite3.Connection,
) -> None:
    """A meeting at 18:00 on Tuesday in Los Angeles is Tuesday's, though it is Wednesday in UTC;
    held on two of the user's calendars it is one meeting."""
    config.save_rep_timezone("America/Los_Angeles")
    second = save_connection(
        database, provider="microsoft", address="maya@personal.io", name="Maya", scopes=(), now=0
    )
    held = datetime(2026, 10, 6, 18, 0, tzinfo=ZoneInfo("America/Los_Angeles")).timestamp()
    for connection_id, item_id in ((_maya(database), "g-1"), (second.id, "ms-1")):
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
                    held,
                    "Pricing call",
                    "priya@northwind.com",
                    False,
                    (("priya@northwind.com", "Priya Shah", "organizer"),),
                )
            ],
            cursor=None,
            reached=0.0,
            done=True,
            now=held + 3600,
        )

    words = batches.batch_words(database, batches.next_batch(database))

    assert "Meetings:\n- 2026-10-06 · “Pricing call”" in words
    assert "times" not in words


def test_a_weekly_meetings_line_says_how_many_invitations_a_guest_never_answered(
    database: sqlite3.Connection,
) -> None:
    connection_id = _maya(database)
    envelopes.read_of(database, connection_id, "calendar", connected_at=0.0, reads_back_to=0.0)
    weekly = [
        Item(
            "meeting",
            f"weekly-{week}",
            "uid-weekly@google.com",
            1_000.0 + week * 7 * 86_400,
            "Weekly sync",
            "maya@example.com",
            True,
            (("raj@northwind.com", "Raj Patel", "attendee"),),
            responses={"raj@northwind.com": response},
        )
        for week, response in enumerate(("needsAction", "accepted", "needsAction"))
    ]
    envelopes.read_back(
        database,
        connection_id,
        "calendar",
        weekly,
        cursor=None,
        reached=0.0,
        done=True,
        now=30 * 86_400,
    )

    words = batches.batch_words(database, batches.next_batch(database))

    assert words.endswith(
        "- “Weekly sync” · 3 times, 1970-01-01 → 1970-01-15"
        " · they never answered the invitation 2 of 3 times"
    )
