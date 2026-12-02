"""What else the user says to forget stays forgotten, by the mark a forgotten person leaves: a
company page comes back by no write, by a domain or a name, and a forgotten line comes back in no
file (a page, a source note, a log heading) and no Touches line, until the user's own word asks
for it (docs/adr/2026-10-25-a-forgotten-person-stays-forgotten.md)."""

import logging
import sqlite3

import pytest

from atlas.store import rolodex_envelopes as envelopes
from atlas.store import rolodex_forgotten as forgotten
from atlas.store import rolodex_log
from atlas.store import rolodex_touches as touches
from atlas.store.rolodex_envelopes import Item
from atlas.store.rolodex_history import history
from atlas.store.rolodex_pages import Change, Refused, read, write
from atlas.store.rolodex_people import leave_out, left_out_of

ACME = """---
kind: company
name: Acme Robotics
other_names: [Acme]
domains: [Acme.io]
updated: 2026-10-23
---

# Acme Robotics

Uncertainties: none.
"""
_DOMAINS = "domains: [Acme.io]\n"
PRIYA = """---
kind: person
name: Priya Shah
handles: [priya@northwind.com]
company: companies/northwind
updated: 2026-10-23
---

# Priya Shah

Uncertainties: none.
"""
LISBON = "moving to Lisbon"


def _forget_acme(database: sqlite3.Connection) -> None:
    acme = forgotten.of_page(ACME, "companies/acme-robotics.md")
    assert acme is not None
    assert acme.kind == "company"
    assert (acme.names, acme.handles) == (("Acme Robotics", "Acme"), ("acme.io",))
    forgotten.mark(database, [acme], now=3_000.0)


def _refused(path: str, text: str, says: str = "Acme Robotics") -> None:
    with pytest.raises(Refused, match=f"The user said to forget {says}"):
        write([Change(path, text)], by="atlas", why="reading")


def test_a_forgotten_company_gets_no_page_again_by_a_domain_or_a_name(
    database: sqlite3.Connection,
) -> None:
    _forget_acme(database)

    _refused("companies/acme-robotics.md", ACME)
    _refused("companies/acme.md", ACME.replace("name: Acme Robotics", "name: AR Inc"))
    _refused("companies/acme-r.md", ACME.replace(_DOMAINS, ""))
    assert read("companies/acme-robotics.md") is None
    # A forgotten company forgets no person, and no one named like it.
    write([Change("people/priya-shah.md", PRIYA)], by="atlas", why="reading")
    named = PRIYA.replace("Priya Shah", "Acme Robotics").replace("priya@", "ar@")
    write([Change("people/acme-robotics.md", named)], by="atlas", why="reading")

    write(
        [Change("companies/acme-robotics.md", ACME)],
        by="user",
        why="the user brought Acme back",
        users_word="Keep a page on Acme Robotics again",
    )
    page = read("companies/acme-robotics.md")
    assert page is not None
    write([Change(page.path, ACME + "\n- Renewed.\n", page.version)], by="atlas", why="reading")


def test_a_forgotten_line_comes_back_in_no_file(database: sqlite3.Connection) -> None:
    write([Change("people/priya-shah.md", PRIYA)], by="atlas", why="reading")
    forgotten.mark(database, [forgotten.of_words(LISBON)], now=3_000.0)
    page = read("people/priya-shah.md")
    assert page is not None

    with pytest.raises(Refused, match="The user said to forget “moving to Lisbon”"):
        write(
            [Change(page.path, PRIYA + "\n- Moving to Lisbon in the spring.\n", page.version)],
            by="atlas",
            why="reading",
        )
    _refused("raw/2026/10/gm-1.md", "Priya: she is moving to lisbon.\n", "“moving to Lisbon”")
    with pytest.raises(Refused, match="The user said to forget"):
        rolodex_log.add("not kept", "lisbon@x.com: moving to Lisbon", at="2026-10-26 09:00")
    # Words that only look like it are kept.
    write(
        [Change(page.path, PRIYA + "\n- Moving to Lisbonne's office.\n", page.version)],
        by="atlas",
        why="reading",
    )

    page = read("people/priya-shah.md")
    assert page is not None
    write(
        [Change(page.path, PRIYA + "\n- **You said** she is moving to Lisbon.\n", page.version)],
        by="user",
        why="the user's word",
        users_word="Note that Priya is moving to Lisbon after all",
    )
    write([Change("raw/2026/10/gm-2.md", "She is moving to Lisbon.\n")], by="atlas", why="r")


def test_the_users_word_about_something_else_brings_back_nothing_they_said_to_forget(
    database: sqlite3.Connection,
) -> None:
    write([Change("people/priya-shah.md", PRIYA)], by="atlas", why="reading")
    acme = forgotten.of_page(ACME, "companies/acme-robotics.md")
    assert acme is not None
    forgotten.mark(database, [forgotten.of_words(LISBON), acme], now=3_000.0)
    page = read("people/priya-shah.md")
    assert page is not None
    stale = PRIYA.replace("updated:", "labels: [VIP]\nupdated:") + "\n- Moving to Lisbon.\n"

    with pytest.raises(Refused, match="The user said to forget “moving to Lisbon”"):
        write(
            [Change(page.path, stale, page.version)],
            by="user",
            why="the user's label",
            users_word="label Priya as VIP",
        )
    with pytest.raises(Refused, match="The user said to forget Acme Robotics"):
        write(
            [Change("companies/acme-robotics.md", ACME)],
            by="user",
            why="the user's label",
            users_word="label Priya as VIP",
        )

    assert database.execute("SELECT COUNT(*) FROM rolodex_forgotten").fetchone() == (2,)


def test_an_opt_out_is_never_blocked_by_what_the_user_said_to_forget(
    database: sqlite3.Connection,
) -> None:
    write([Change("people/priya-shah.md", PRIYA)], by="atlas", why="reading")
    tom_text = PRIYA.replace("Priya Shah", "Tom Reed").replace("priya@", "tom@")
    tom = forgotten.of_page(tom_text, "people/tom-reed.md")
    assert tom is not None
    forgotten.mark(database, [forgotten.of_words(LISBON), tom], now=3_000.0)
    why = "Replied: I'm moving to Lisbon, please stop writing."

    # Someone new, named by the line or by a forgotten person's name, and someone with a page.
    leave_out("ana@x.com", by="them", why=why, source="campaign", name="Ana (moving to Lisbon)")
    leave_out("tom@new.com", by="them", why="Unsubscribed.", source="campaign", name="Tom Reed")
    leave_out("priya@northwind.com", by="them", why=why, source="campaign")

    left = left_out_of(["ana@x.com", "tom@new.com", "priya@northwind.com"])
    assert sorted(left) == ["ana@x.com", "priya@northwind.com", "tom@new.com"]
    tom_page = read("people/tom-new-com.md")
    assert tom_page is not None
    assert "Tom Reed" not in tom_page.text
    # The opt-out lifted nothing: the line still stays out of the rest of a page.
    page = read("people/priya-shah.md")
    assert page is not None
    with pytest.raises(Refused, match="The user said to forget"):
        write(
            [Change(page.path, page.text + "\n- Moving to Lisbon in May.\n", page.version)],
            by="atlas",
            why="reading",
        )


def _mail(subject: str) -> Item:
    return Item(
        "email",
        f"m-{subject}",
        f"t-{subject}",
        1_000.0,
        subject,
        "priya@northwind.com",
        False,
        (("priya@northwind.com", "Priya Shah", "from"),),
    )


def test_touches_leave_out_a_thread_a_forgotten_line_names(
    database: sqlite3.Connection, caplog: pytest.LogCaptureFixture
) -> None:
    (connection_id,) = database.execute("SELECT id FROM connections").fetchone()
    envelopes.read_of(database, connection_id, "mail", connected_at=0.0, reads_back_to=0.0)
    envelopes.read_back(
        database,
        connection_id,
        "mail",
        [_mail("Pricing"), _mail("Moving to Lisbon")],
        cursor=None,
        reached=0.0,
        done=True,
        now=3_000.0,
    )
    write([Change("people/priya-shah.md", PRIYA)], by="atlas", why="reading")
    forgotten.mark(database, [forgotten.of_words(LISBON)], now=3_000.0)

    with caplog.at_level(logging.WARNING):
        assert touches.refresh(database) == 1
    assert caplog.records == []
    page = read("people/priya-shah.md")
    assert page is not None
    assert "Pricing" in page.text
    assert "Lisbon" not in page.text
    # History says the change in the user's words, never the section's name.
    assert history("people/priya-shah.md")[0].why == "Listed the latest emails and meetings"
