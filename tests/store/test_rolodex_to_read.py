"""The Rolodex's list of people to read names each person as their mail's headers do, and never by
an address standing where a name should."""

import sqlite3

from atlas.store import rolodex_envelopes as envelopes
from atlas.store import rolodex_to_read as to_read
from atlas.store.rolodex_envelopes import Item


def test_a_headers_name_that_is_only_an_address_names_nobody(database: sqlite3.Connection) -> None:
    """Live 2026-11-03 13 Rolodex rows were bare addresses."""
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
