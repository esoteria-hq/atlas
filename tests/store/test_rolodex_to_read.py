"""The Rolodex's list of people to read names each person as their mail's headers do, never by an
address standing where a name should, and says of each account whether anyone on it is left."""

import sqlite3

from atlas.store import rolodex_envelopes as envelopes
from atlas.store import rolodex_to_read as to_read
from atlas.store.connections import save_connection
from atlas.store.rolodex_envelopes import Item


def test_a_headers_name_that_is_only_an_address_names_nobody(database: sqlite3.Connection) -> None:
    (connection_id,) = database.execute("SELECT id FROM connections").fetchone()
    envelopes.read_of(database, connection_id, "mail", connected_at=0.0, reads_back_to=0.0)
    envelopes.read_back(
        database,
        connection_id,
        "mail",
        [
            Item(
                "email",
                f"m-{n}",
                f"t-{n}",
                1_000.0 + n,
                "Draft",
                sender,
                False,
                ((sender, name, "from"),),
            )
            for n, (sender, name) in enumerate(
                [
                    ("bpavan.example@gmail.com", "bpavan.example@gmail.com"),
                    ("bpavan.example@gmail.com", "bpavan.example@gmail.com"),
                    ("bpavan.example@gmail.com", "Kiran B"),
                    ("hrishi@cse.iitk.ac.in", "hrishi@cse.iitk.ac.in"),
                ]
            )
        ],
        cursor=None,
        reached=0.0,
        done=True,
        now=3_000.0,
    )

    people = to_read.next_batch(database, people=10, threads=10)

    assert {person.address: person.name for person in people} == {
        "bpavan.example@gmail.com": "Kiran B",
        "hrishi@cse.iitk.ac.in": "",
    }


def _kept_from(database: sqlite3.Connection, connection_id: str, *senders: str) -> None:
    envelopes.read_of(database, connection_id, "mail", connected_at=0.0, reads_back_to=0.0)
    envelopes.read_back(
        database,
        connection_id,
        "mail",
        [
            Item("email", f"m-{n}", f"t-{n}", 1_000.0 + n, "Hi", at, False, ((at, "", "from"),))
            for n, at in enumerate(senders)
        ],
        cursor=None,
        reached=0.0,
        done=True,
        now=3_000.0,
    )


def test_each_account_goes_on_until_a_reading_settled_everyone_on_it(
    database: sqlite3.Connection,
) -> None:
    (mail,) = database.execute("SELECT id FROM connections").fetchone()
    work, quiet = (
        save_connection(database, provider="google", address=address, name="", scopes=(), now=1).id
        for address in ("maya@work.io", "maya@quiet.io")
    )
    _kept_from(database, mail, "tom@northwind.com", "priya@northwind.com")
    _kept_from(database, work, "tom@northwind.com")

    def left() -> list[bool]:
        return [to_read.anyone_unread(database, each) for each in (mail, work, quiet)]

    assert left() == [True, True, False]

    (first,) = to_read.next_batch(database, people=1, threads=10)
    assert first.address == "priya@northwind.com"
    to_read.give(database, "reading-1", [first], log_headings=0)
    to_read.settle(database, "reading-1", ["priya@northwind.com"], [])
    assert left() == [True, True, False]

    batch = to_read.next_batch(database, people=10, threads=10)
    to_read.give(database, "reading-2", batch, log_headings=0)
    assert to_read.waiting(database) == 0
    assert left() == [True, True, False]

    to_read.settle(database, "reading-2", [], ["tom@northwind.com"])
    assert left() == [False, False, False]


def test_people_waiting_on_one_account_dont_make_atlas_walk_anothers_mail_for_each(
    database: sqlite3.Connection,
) -> None:
    (mail,) = database.execute("SELECT id FROM connections").fetchone()
    work = save_connection(
        database, provider="google", address="maya@work.io", name="", scopes=(), now=1
    ).id
    _kept_from(database, work, *["tom@northwind.com"] * 300)
    to_read.give(
        database, "reading-1", to_read.next_batch(database, people=1, threads=1), log_headings=0
    )
    to_read.settle(database, "reading-1", ["tom@northwind.com"], [])
    _kept_from(database, mail, *(f"p{n}@northwind.com" for n in range(100)))
    steps = 0

    def step() -> int:
        nonlocal steps
        steps += 100
        return 0

    database.set_progress_handler(step, 100)
    try:
        assert not to_read.anyone_unread(database, work)
    finally:
        database.set_progress_handler(None, 0)
    assert steps < 30_000, "each of the 100 people waiting was looked for in all 300 messages"
