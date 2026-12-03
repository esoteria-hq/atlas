"""Who is left out comes from the Rolodex's pages (and the campaign-only list): matched by address,
by name at a company, and by a LinkedIn profile or phone on their page."""

from contextlib import closing

import pytest

from atlas import config
from atlas.store import left_out
from atlas.store.atlas_lookup_exclusions import excluded
from atlas.store.db import connect
from atlas.store.left_out import LeftOutPerson, left_out_among, left_out_people, refusal
from atlas.store.rolodex_pages import Change, write
from atlas.store.rolodex_people import left_out_pages

PRIYA = """---
kind: person
name: Priya Shah
handles: [priya@northwind.com, ps.example@gmail.com, "+1 (415) 555-0100", "linkedin:in/priya-shah"]
company: companies/northwind
left_out: {by: them, source: raw/2026/10/r.md, why: Please stop emailing me}
updated: 2026-10-23
---

Uncertainties: none.
"""
DAN = """---
kind: person
name: Dan Ortiz
handles: ["whatsapp:+44 7700 900123", "slack:T0ESO/U0DAN"]
left_out: {by: user, source: chat}
updated: 2026-10-23
---

Uncertainties: none.
"""
ANA = """---
kind: person
name: Ana Lopez
handles: [ana@kite.io]
updated: 2026-10-23
---

Uncertainties: none.
"""
NORTHWIND = """---
kind: company
name: Northwind
updated: 2026-10-23
---

Uncertainties: none.
"""


@pytest.fixture(autouse=True)
def rolodex() -> None:
    write(
        [
            Change("people/priya-shah.md", PRIYA),
            Change("people/dan-ortiz.md", DAN),
            Change("people/ana-lopez.md", ANA),
            Change("companies/northwind.md", NORTHWIND),
        ],
        by="user",
        why="reading",
        users_word="leave them out",
    )


def test_everyone_left_out_comes_from_their_pages_and_the_campaign_list() -> None:
    with closing(connect()) as database:
        left_out.leave_out(database, name="Lena Berg", company="Fabrikam", now=0)

        assert left_out_people(database) == [
            LeftOutPerson("", "Lena Berg", "Fabrikam"),
            LeftOutPerson("", "Dan Ortiz", ""),
            LeftOutPerson("priya@northwind.com", "Priya Shah", "Northwind"),
            LeftOutPerson("ps.example@gmail.com", "Priya Shah", "Northwind"),
        ]


def test_addresses_and_whole_headers_find_who_is_left_out() -> None:
    held = left_out_among(["Ana <ana@kite.io>, Priya <PRIYA@northwind.com>", "x@y.com"])

    assert [(address, who.name, who.by, who.why) for address, who in held] == [
        ("priya@northwind.com", "Priya Shah", "them", "Please stop emailing me")
    ]


@pytest.mark.parametrize(
    "written",
    ["+1 (415) 555-0100", "(415) 555-0100", "415-555-0100", "4155550100", "tel:+14155550100"],
)
def test_a_number_finds_who_is_left_out_however_it_is_written(written: str) -> None:
    config.save_rep_timezone("America/Los_Angeles")

    held = left_out_among([written])

    assert [(number, who.name) for number, who in held] == [(written, "Priya Shah")]


@pytest.mark.parametrize("handle", ["whatsapp:+447700900123", "slack:T0ESO/U0DAN"])
def test_a_whatsapp_or_slack_handle_finds_who_is_left_out(handle: str) -> None:
    held = left_out_among([handle])

    assert [(written, who.name) for written, who in held] == [(handle, "Dan Ortiz")]


def test_a_number_beside_an_address_is_still_looked_at() -> None:
    config.save_rep_timezone("America/Los_Angeles")

    held = left_out_among(["ana@kite.io", "(415) 555-0100"])

    assert [(number, who.name) for number, who in held] == [("(415) 555-0100", "Priya Shah")]


def test_the_refusal_says_who_left_them_out_and_why() -> None:
    ((address, priya),) = left_out_among(["priya@northwind.com"])
    assert refusal(address, priya) == (
        "Atlas leaves Priya Shah (priya@northwind.com) out of every draft: they asked not to be"
        " written to (Please stop emailing me)."
    )
    (dan,) = [who for who in left_out_pages() if who.by == "user"]
    assert refusal("+447700900123", dan, of_every="invite") == (
        "Atlas leaves Dan Ortiz (+447700900123) out of every invite: the user asked it to."
        " The user can lift it by telling Atlas to write to them again."
    )


def test_supplier_lookups_know_left_out_profiles_and_phones() -> None:
    with closing(connect()) as database:
        assert excluded(database, linkedin="https://www.linkedin.com/in/priya-shah/")
        assert excluded(database, phone="415-555-0100")
        assert excluded(database, phone="+44 7700 900123")
        assert not excluded(database, linkedin="linkedin.com/in/ana-lopez")
        assert not excluded(database, email="ana@kite.io")
