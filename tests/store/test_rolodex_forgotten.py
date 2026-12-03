"""A person the user said to forget stays forgotten: the Rolodex's list of people to read leaves
their addresses out, so its reading neither reads them again nor names them beside someone
else's meeting, and no write of a page, by any path, brings them back until the user's own word
does. Asking not to be written to still holds: a record of their address alone, Left out."""

import datetime
import logging
import sqlite3

import pytest

from atlas.store import rolodex_envelopes as envelopes
from atlas.store import rolodex_forgotten as forgotten
from atlas.store import rolodex_to_read as to_read
from atlas.store import rolodex_touches as touches
from atlas.store import trail_rolodex
from atlas.store.rolodex_envelopes import Item
from atlas.store.rolodex_forget import forget
from atlas.store.rolodex_pages import Change, Refused, read, write
from atlas.store.rolodex_people import crm_person, leave_out, left_out_of

TOM = """---
kind: person
name: Tom Reed
other_names: [Tommy Reed]
handles: [Tom@Northwind.com, "+1 (415) 555-0101"]
updated: 2026-10-23
---

# Tom Reed

Uncertainties: none.
"""
_HANDLES = 'handles: [Tom@Northwind.com, "+1 (415) 555-0101"]\n'
A_FIRM = """---
kind: company
name: Tom Reed
updated: 2026-10-23
---

Uncertainties: none.
"""


def _mail_and_a_meeting() -> list[Item]:
    return [
        Item(
            "email",
            "m-1",
            "t-pricing",
            1_000.0,
            "Pricing",
            "tom@northwind.com",
            False,
            (
                ("tom@northwind.com", "Tom Reed", "from"),
                ("priya@northwind.com", "Priya Shah", "cc"),
            ),
        ),
        Item(
            "meeting",
            "e-1",
            "e-1",
            2_000.0,
            "Kickoff",
            "priya@northwind.com",
            False,
            (
                ("priya@northwind.com", "Priya Shah", "organizer"),
                ("tom@northwind.com", "Tom Reed", "attendee"),
            ),
        ),
    ]


def _kept(database: sqlite3.Connection) -> str:
    """Maya's mail and meeting with Tom and Priya, kept; the connection's id."""
    (connection_id,) = database.execute("SELECT id FROM connections").fetchone()
    envelopes.read_of(database, connection_id, "mail", connected_at=0.0, reads_back_to=0.0)
    envelopes.read_back(
        database,
        connection_id,
        "mail",
        _mail_and_a_meeting(),
        cursor=None,
        reached=0.0,
        done=True,
        now=3_000.0,
    )
    return str(connection_id)


def test_a_forgotten_person_leaves_the_list_of_people_to_read(database: sqlite3.Connection) -> None:
    connection_id = _kept(database)
    assert to_read.waiting(database) == 2
    tom = forgotten.of_page(TOM, "people/tom-reed.md")
    assert tom is not None
    forgotten.mark(database, [tom], now=3_000.0)

    assert to_read.waiting(database) == 1
    assert to_read.waiting(database, connection_id) == 1
    (priya,) = to_read.next_batch(database, people=10, threads=10)
    assert priya.address == "priya@northwind.com"
    # Priya's meeting doesn't name him to the reading either.
    assert [meeting.others for meeting in priya.meetings] == [()]


def _forget_tom(database: sqlite3.Connection) -> None:
    tom = forgotten.of_page(TOM, "people/tom-reed.md")
    assert tom is not None
    assert tom.names == ("Tom Reed", "Tommy Reed")
    assert tom.handles == ("tom@northwind.com", "+14155550101")
    forgotten.mark(database, [tom], now=3_000.0)


def _refused(text: str, path: str = "people/tom-reed.md") -> None:
    with pytest.raises(Refused, match="The user said to forget Tom Reed"):
        write([Change(path, text)], by="atlas", why="reading")


def test_no_write_brings_a_forgotten_person_back_by_a_handle_or_a_name(
    database: sqlite3.Connection,
) -> None:
    _forget_tom(database)

    _refused(TOM)
    _refused(TOM.replace("Tom@Northwind.com, ", ""), "people/t-reed.md")
    _refused(TOM.replace(_HANDLES, ""))
    # The same person reached at a handle no kept page holds, a Slack handle say.
    _refused(TOM.replace(_HANDLES, "handles: [slack:U0TOM]\n"), "people/tom.md")
    assert [read(p) for p in ("people/tom-reed.md", "people/t-reed.md", "people/tom.md")] == [
        None,
        None,
        None,
    ]
    # A company page names no person.
    write([Change("companies/tom-reed.md", A_FIRM)], by="atlas", why="reading")


def test_someone_else_of_the_same_name_keeps_their_page_and_a_new_one_takes_the_users_word(
    database: sqlite3.Connection,
) -> None:
    globex = TOM.replace(_HANDLES, "handles: [tom@globex.com]\n")
    write([Change("people/tom-reed-globex.md", globex)], by="atlas", why="reading")
    _forget_tom(database)

    kept = read("people/tom-reed-globex.md")
    assert kept is not None
    edited = globex + "\n- Moved to Globex's sales team.\n"
    write([Change(kept.path, edited, kept.version)], by="atlas", why="reading")

    initech = TOM.replace(_HANDLES, "handles: [tom@initech.com]\n")
    _refused(initech, "people/tom-reed-initech.md")
    write(
        [Change("people/tom-reed-initech.md", initech)],
        by="user",
        why="the user's namesake",
        users_word="Keep a page on Tom Reed at Initech, a different Tom",
    )
    # The forgotten Tom stays forgotten: the word was for someone else.
    _refused(TOM)


def test_the_users_word_brings_a_forgotten_person_back(database: sqlite3.Connection) -> None:
    _kept(database)
    _forget_tom(database)
    assert to_read.waiting(database) == 1

    write(
        [Change("people/tom-reed.md", TOM)],
        by="user",
        why="the user brought Tom back",
        users_word="Keep a page on Tom Reed again",
    )

    assert to_read.waiting(database) == 2
    page = read("people/tom-reed.md")
    assert page is not None
    # Once back, a reading keeps his page as any other.
    write([Change(page.path, TOM + "\n- Back on the deal.\n", page.version)], by="atlas", why="r")


def test_a_forgotten_person_who_asks_not_to_be_written_to_is_left_out_by_their_address_alone(
    database: sqlite3.Connection, caplog: pytest.LogCaptureFixture
) -> None:
    _kept(database)
    _forget_tom(database)
    crm = {"account": "hubspot:1", "record": "contact:77", "owner": "user"}
    with pytest.raises(Refused, match="The user said to forget Tom Reed"):
        crm_person("tom@northwind.com", name="Tom Reed", crm=crm, why="a campaign's contact")

    path = leave_out(
        "tom@northwind.com",
        by="them",
        why="please take me off your list",
        source="campaign c-1 reply e-1",
        name="Tom Reed",
    )
    phone = leave_out(
        "+1 415 555 0101",
        by="user",
        why="the user said never to call him",
        source="chat",
        name="Tom Reed",
        users_word="never call Tom",
    )

    left = left_out_of(["tom@northwind.com", "+14155550101"])
    assert {address: who.by for address, who in left.items()} == {
        "tom@northwind.com": "them",
        "+14155550101": "user",
    }
    for each in (path, phone):
        page = read(each)
        assert page is not None and page.top is not None
        assert "Tom" not in page.text
    # Still forgotten: nothing more joins the record, from a reading or from the envelopes.
    page = read(path)
    assert page is not None
    with pytest.raises(Refused, match="The user said to forget Tom Reed"):
        write(
            [Change(path, page.text + "- Asked for the pilot's price.\n", page.version)],
            by="atlas",
            why="reading",
        )
    _refused(TOM.replace(_HANDLES, ""))
    with caplog.at_level(logging.WARNING):
        assert touches.refresh(database) == 0
    assert caplog.records == []
    assert read(path) == page


_AS_NAMED = TOM.replace("other_names: [Tommy Reed]\n", "")


def test_a_page_at_a_new_address_cant_take_a_forgotten_persons_name_later(
    database: sqlite3.Connection,
) -> None:
    _forget_tom(database)
    gmail = _AS_NAMED.replace(_HANDLES, "handles: [tr1975.example@gmail.com]\n")
    # A reading may keep a page of an address alone, named by it.
    write(
        [Change("people/tr.md", gmail.replace("Tom Reed", "tr1975.example@gmail.com"))],
        by="atlas",
        why="r",
    )
    page = read("people/tr.md")
    assert page is not None

    with pytest.raises(Refused, match="The user said to forget Tom Reed"):
        write([Change(page.path, gmail, page.version)], by="atlas", why="reading: named")
    # Nor does a record keeping someone Left out at a new address grow into his page.
    path = leave_out(
        "t.reed.example@me.com", by="them", why="unsubscribe", source="c-1", name="Tom Reed"
    )
    record = read(path)
    assert record is not None
    named = record.text.replace("name: t.reed.example@me.com", "name: Tom Reed")
    grown = named.replace("# t.reed.example@me.com", "# Tom Reed") + "\n- CFO at Northwind.\n"
    with pytest.raises(Refused, match="The user said to forget Tom Reed"):
        write([Change(path, grown, record.version)], by="atlas", why="reading")


@pytest.mark.parametrize("name", ["Tom A. Reed", "Reed, Tom", "Tom Reed (Northwind)", "TOM  REED"])
def test_a_forgotten_persons_name_written_another_way_brings_them_back_no_more(
    database: sqlite3.Connection, name: str
) -> None:
    _forget_tom(database)
    page = _AS_NAMED.replace(_HANDLES, "handles: [new@gmail.com]\n")
    _refused(page.replace("name: Tom Reed", f'name: "{name}"'), "people/x.md")


def test_the_touches_name_a_forgotten_person_on_no_other_page(database: sqlite3.Connection) -> None:
    _kept(database)
    priya = "---\nkind: person\nname: Priya Shah\nhandles: [priya@northwind.com]\n"
    write(
        [
            Change(
                "people/priya-shah.md",
                priya + "updated: 2026-10-23\n---\n\n# Priya Shah\n\nUncertainties: none.\n",
            )
        ],
        by="atlas",
        why="r",
    )
    _forget_tom(database)
    database.execute(
        "UPDATE rolodex_items SET subject = 'Tom Reed <> Maya intro' WHERE kind = 'meeting'"
    )
    database.commit()

    touches.refresh(database)

    page = read("people/priya-shah.md")
    assert page is not None
    assert "Tom" not in page.text


def test_the_trail_names_no_forgotten_person_and_counts_no_forget_as_atlas_s_update(
    database: sqlite3.Connection,
) -> None:
    connection_id = _kept(database)
    left_out = "left_out: {by: them, source: gm-3, why: asked to stop}\nupdated:"
    write([Change("people/tom-reed.md", TOM.replace("updated:", left_out))], by="atlas", why="r")
    forget(lines=[], pages=["people/tom-reed.md"], why="the user asked")
    _forget_tom(database)
    assert trail_rolodex.page_updates(database, datetime.UTC) == []

    # The user forgets an address of his too, from which he later asks not to be written to:
    # Atlas's own change, named by the address alone, never by what his mail called him.
    database.execute(
        "INSERT INTO rolodex_item_people (connection_id, kind, item_id, address, name, role)"
        " VALUES (?, 'email', 'm-1', 't.reed.example@me.com', 'Tom Reed', 'cc')",
        (connection_id,),
    )
    database.commit()
    forgotten.mark(database, [forgotten.of_handle("t.reed.example@me.com")], now=3_000.0)
    leave_out("t.reed.example@me.com", by="them", why="unsubscribe", source="c-1", name="Tom Reed")

    texts = [entry.text for entry in trail_rolodex.page_updates(database, datetime.UTC)]
    assert texts and not any("Tom Reed" in text for text in texts)


NORTHWIND = """---
kind: company
name: Northwind
domains: [northwind.com]
updated: 2026-10-23
---

# Northwind

Their contact is new.

Uncertainties: none.
"""


def _northwind(says: str) -> Change:
    page = read("companies/northwind.md")
    text = NORTHWIND.replace("Their contact is new.", says)
    return Change("companies/northwind.md", text, page.version if page else None)


def test_no_write_names_a_forgotten_person_in_another_files_words(
    database: sqlite3.Connection,
) -> None:
    write([_northwind("Their contact is new.")], by="atlas", why="reading")
    _forget_tom(database)

    for says in ("Their contact, Tom Reed, asked for a case study.", "Write to tom@northwind.com."):
        with pytest.raises(Refused, match="The user said to forget Tom Reed") as refused:
            write([_northwind(says)], by="atlas", why="reading")
        assert "Write the rest without" in str(refused.value)
    with pytest.raises(Refused, match="The user said to forget Tom Reed"):
        note = "# Pricing\n\nFrom Reed, Tom <tom@northwind.com>: send the case study.\n"
        write([Change("raw/2026/11/pricing.md", note)], by="atlas", why="reading")
    page = read("companies/northwind.md")
    assert page is not None
    assert "Tom" not in page.text
    assert read("raw/2026/11/pricing.md") is None
    # A first name alone is too many people to refuse.
    write([_northwind("Tom asked for a case study.")], by="atlas", why="reading")


def test_a_file_that_named_a_forgotten_person_before_keeps_their_name_and_the_users_word_names_them(
    database: sqlite3.Connection,
) -> None:
    write([_northwind("Their contact, Tom Reed, asked for a case study.")], by="atlas", why="r")
    _forget_tom(database)

    write(
        [_northwind("Their contact, Tom Reed, asked for a case study twice.")], by="atlas", why="r"
    )
    write([_northwind("Their contact is new.")], by="atlas", why="reading")
    write(
        [_northwind("Their contact was Tom Reed.")],
        by="user",
        why="the user said who their contact was",
        users_word="Note on Northwind that their contact was Tom Reed",
    )

    page = read("companies/northwind.md")
    assert page is not None
    assert "Their contact was Tom Reed." in page.text
    # Naming him on another page is no wish to keep his page: he stays forgotten.
    _refused(TOM)


def test_a_namesake_the_rolodex_keeps_may_be_named(database: sqlite3.Connection) -> None:
    globex = TOM.replace(_HANDLES, "handles: [tom@globex.com]\n")
    write([Change("people/tom-reed-globex.md", globex)], by="atlas", why="reading")
    _forget_tom(database)

    write([_northwind("Their contact, Tom Reed, asked for a case study.")], by="atlas", why="r")
