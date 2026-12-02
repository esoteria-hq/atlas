"""The Rolodex's pages as the rest of the engine asks of them: whose page an address is, who is
Left out (and leaving someone out at once), deals on company pages and CRM links, and keeping a
page in step with a CRM change the user asked for."""

import datetime
from typing import Any

import pytest

from atlas import config
from atlas.store import rolodex_history, rolodex_pages
from atlas.store.rolodex_history import history
from atlas.store.rolodex_pages import Change, Refused, read, write
from atlas.store.rolodex_people import (
    crm_links_in,
    crm_links_of,
    crm_person,
    deal_by_key,
    deals_of,
    leave_out,
    left_out_of,
    left_out_pages,
    link_crm,
    name_of,
    names_of,
    update_deal,
)

PRIYA = """---
kind: person
name: Priya Shah
handles: [priya@northwind.com, "+1 (415) 555-0100"]
company: companies/northwind
crm: {account: hubspot:1, record: contact:9, owner: user}
updated: 2026-10-23
---

Uncertainties: none.
"""
NORTHWIND = """---
kind: company
name: Northwind
deals:
  - {name: Pilot, stage: negotiating, amount: 30000, currency: USD, next_step: send terms,
     crm: {account: hubspot:1, record: deal:4, owner: user}}
updated: 2026-10-23
---

Uncertainties: none.
"""


@pytest.fixture(autouse=True)
def rolodex() -> None:
    write(
        [Change("people/priya-shah.md", PRIYA), Change("companies/northwind.md", NORTHWIND)],
        by="atlas",
        why="reading",
    )


def test_an_address_or_phone_finds_its_page() -> None:
    assert name_of("PRIYA@northwind.com") == "Priya Shah"
    assert name_of("+14155550100") == "Priya Shah"
    assert name_of("nobody@example.com") is None


def test_many_addresses_are_named_at_once_by_the_address_as_given() -> None:
    assert names_of(["PRIYA@northwind.com", "+14155550100", "nobody@example.com"]) == {
        "PRIYA@northwind.com": "Priya Shah",
        "+14155550100": "Priya Shah",
    }


def test_leaving_out_someone_known_or_new_holds_at_once() -> None:
    assert left_out_pages() == []

    leave_out("priya@northwind.com", by="them", why="asked to stop", source="raw/2026/10/r.md")
    path = leave_out("tom@fabrikam.com", by="them", why="unsubscribed", source="provider")

    assert path == "people/tom.md"
    left = left_out_of(["Priya@Northwind.com", "tom@fabrikam.com", "lena@x.com"])
    assert {address: (who.name, who.by, who.why) for address, who in left.items()} == {
        "Priya@Northwind.com": ("Priya Shah", "them", "asked to stop"),
        "tom@fabrikam.com": ("tom", "them", "unsubscribed"),
    }
    assert [who.path for who in left_out_pages()] == ["people/priya-shah.md", "people/tom.md"]
    assert history("people/priya-shah.md")[0].why == "Left out: asked to stop"


def test_left_out_holds_however_their_number_or_address_is_written() -> None:
    # Audit 2026-11-16 (issue 12): a number Left out as one way of writing it wasn't found
    # written another, so a text could reach someone who asked to stop.
    config.save_rep_timezone("America/Los_Angeles")
    leave_out("+1 (415) 555-0199", by="them", why="STOP", source="imessage")
    leave_out("415-555-0177", by="them", why="STOP", source="raw/2026/10/s.md")
    leave_out("tom@fabrikam.com", by="them", why="unsubscribed", source="provider")

    written = [
        "(415) 555-0199",
        "4155550199",
        "tel:+14155550199",
        "+14155550177",
        "(415) 555-0177",
        "Tom <tom@fabrikam.com>",
        "mailto:Tom@Fabrikam.com",
    ]
    assert set(left_out_of(written)) == set(written)


@pytest.mark.parametrize(
    "handle",
    [
        "Priya <priya@northwind.com>",
        "mailto:priya@northwind.com",
        "tel:+14155550100",
        "(415) 555-0100",
    ],
)
def test_a_handle_another_page_holds_is_refused_however_it_is_written(handle: str) -> None:
    config.save_rep_timezone("America/New_York")
    lena = "---\nkind: person\nname: Lena\nhandles: ['{}']\nupdated: 2026-10-23\n---\n"
    lena += "\nUncertainties: none.\n"

    with pytest.raises(Refused, match="already on people/priya-shah.md"):
        write([Change("people/lena.md", lena.format(handle))], by="atlas", why="reading")


def test_leaving_out_by_the_user_needs_their_words() -> None:
    with pytest.raises(Refused, match="user's own words"):
        leave_out("priya@northwind.com", by="user", why="no", source="chat")

    leave_out("priya@northwind.com", by="user", why="no", source="chat", users_word="stop her")

    page = read("people/priya-shah.md")
    assert page is not None and page.top is not None and page.top.left_out == "user"


def test_deals_and_crm_links_come_from_the_pages() -> None:
    (deal,) = deals_of("people/priya-shah.md")
    assert (deal.key, deal.amount, deal.currency, deal.next_step, deal.open) == (
        "companies/northwind.md#Pilot",
        30000.0,
        "USD",
        "send terms",
        True,
    )
    assert deal_by_key("companies/northwind.md#Pilot") == deal


def test_a_pages_crm_links_name_the_account_word_and_record() -> None:
    (person,) = crm_links_of("people/priya-shah.md")
    (deal,) = crm_links_of("companies/northwind.md#Pilot")

    assert (person.path, person.deal, person.account, person.word, person.record_id) == (
        "people/priya-shah.md",
        None,
        "hubspot:1",
        "contact",
        "9",
    )
    assert (deal.path, deal.deal, deal.word, deal.record_id, deal.owner) == (
        "companies/northwind.md",
        "companies/northwind.md#Pilot",
        "deal",
        "4",
        "user",
    )
    assert crm_links_of("companies/northwind.md#Nothing") == []
    assert {link.record_id for link in crm_links_in({"hubspot:1"})} == {"9", "4"}
    assert crm_links_in({"hubspot:2"}) == []


def test_linking_a_crm_record_writes_it_on_the_page_once() -> None:
    crm = {"account": "hubspot:1", "record": "contact:10", "owner": "user"}

    assert link_crm("people/priya-shah.md", crm, why="HubSpot contact 10 changed")
    assert not link_crm("people/priya-shah.md", crm, why="again")

    (link,) = crm_links_of("people/priya-shah.md")
    assert link.record_id == "10"
    assert history("people/priya-shah.md")[0].why == "HubSpot contact 10 changed"


def test_a_crm_person_gets_a_minimal_page_when_none_holds_their_address() -> None:
    crm = {"account": "hubspot:1", "record": "contact:77", "owner": "user"}

    path = crm_person("lena@contoso.com", name="Lena Park", crm=crm, why="campaign contact")
    known = crm_person("PRIYA@northwind.com", name="P", crm=crm, why="campaign contact")

    assert (path, known) == ("people/lena-park.md", "people/priya-shah.md")
    page = read(path)
    assert page is not None and page.top is not None
    assert (page.top.name, page.top.handles, page.top.fields["crm"]) == (
        "Lena Park",
        ("lena@contoso.com",),
        crm,
    )
    linked = {link.path for link in crm_links_in({"hubspot:1"}) if link.record_id == "77"}
    assert linked == {"people/lena-park.md", "people/priya-shah.md"}


def test_a_deal_takes_new_fields_and_drops_emptied_ones() -> None:
    changed = update_deal(
        "companies/northwind.md#Pilot",
        why="HubSpot deal 4 changed",
        stage="won",
        crm_stage="Closed won",
        amount=42000.5,
        next_step=None,
        close=datetime.date(2026, 11, 30),
    )

    deal = deal_by_key("companies/northwind.md#Pilot")
    assert changed and deal is not None
    assert (deal.stage, deal.crm_stage, deal.amount, deal.currency, deal.next_step) == (
        "won",
        "Closed won",
        42000.5,
        "USD",
        None,
    )
    assert deal.close == "2026-11-30"
    assert not update_deal("companies/northwind.md#Pilot", why="again", stage="won")
    with pytest.raises(Refused, match="no deal"):
        update_deal("companies/northwind.md#Other", why="x", stage="won")


def test_a_page_write_retries_once_when_the_page_changed_meanwhile(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    real = rolodex_pages.write
    calls: list[str] = []

    def changed_once(changes: list[Change], **kwargs: Any) -> rolodex_pages.Commit:
        calls.append(changes[0].path)
        if len(calls) == 1:
            raise Refused(f"{changes[0].path} changed since you read it: read it again and redo")
        return real(changes, **kwargs)

    monkeypatch.setattr(rolodex_pages, "write", changed_once)
    crm = {"account": "hubspot:1", "record": "contact:11", "owner": "user"}

    assert link_crm("people/priya-shah.md", crm, why="linked")
    assert len(calls) == 2


SAID_ON_PRIYA = 'Deal: "Pilot", {} USD; she said "30k is our ceiling".\n\nUncertainties: none.\n'
INDEX_SAYS = """# Rolodex

## People

- [[people/priya-shah]] — buyer at Northwind; the Pilot ({}) is negotiating — 2026-10-23
- [[people/lena-park]] — Contoso's 30k trial — 2026-10-23

## Companies

- [[companies/northwind]] — the {} pilot, with Priya — 2026-10-23
"""


def _text(path: str) -> str:
    page = read(path)
    assert page is not None
    return page.text


def _version(path: str) -> str | None:
    page = read(path)
    return page.version if page else None


def test_a_new_amount_is_said_on_the_deals_people_and_its_index_lines_in_one_change() -> None:
    # Live 2026-11-07 (L case 2) while the Acme pilot was the user's $30,000, Acme's page said it
    # but Priya's page and the index still said 40,000.
    on_the_pilot = "next_step: send terms, people: [people/priya-shah],"
    write(
        [
            Change(
                "companies/northwind.md",
                NORTHWIND.replace("next_step: send terms,", on_the_pilot),
                _version("companies/northwind.md"),
            ),
            Change(
                "people/priya-shah.md",
                PRIYA.replace("Uncertainties: none.\n", SAID_ON_PRIYA.format("30,000")),
                _version("people/priya-shah.md"),
            ),
            Change(
                rolodex_pages.INDEX,
                INDEX_SAYS.format("30,000 USD", "30,000 USD"),
                _version(rolodex_pages.INDEX),
            ),
        ],
        by="atlas",
        why="reading",
    )
    before = {path: _text(path) for path in ("people/priya-shah.md", rolodex_pages.INDEX)}

    assert update_deal("companies/northwind.md#Pilot", why="HubSpot deal 4 changed", amount=42000)

    # Her page's words and the index's lines for her and Northwind say the new amount; a quote,
    # and another deal's figure on the index, stay as they were.
    assert _text("people/priya-shah.md").endswith(SAID_ON_PRIYA.format("42,000"))
    assert _text(rolodex_pages.INDEX) == INDEX_SAYS.format("42,000 USD", "42,000 USD")
    (change, *_) = history()
    assert set(change.paths) == {
        "companies/northwind.md",
        "people/priya-shah.md",
        rolodex_pages.INDEX,
    }
    # Undo puts every one of them back.
    rolodex_history.undo(change.id, by="user", why="Undo, from History")
    assert {path: _text(path) for path in before} == before


TWO_DEALS = """---
kind: company
name: Northwind
deals:
  - {name: 2025 contract, stage: won, amount: 40000, currency: USD}
  - {name: 2026 renewal, stage: negotiating, amount: 40000, currency: USD,
     people: [people/priya-shah]}
updated: 2026-10-23
---

The 2025 contract closed at $40,000; the 2026 renewal is quoted at $40,000.

Uncertainties: none.
"""
ON_PRIYA = "Signed the 2025 contract ($40,000); negotiating the renewal ($40,000).\n\n"


def _words(path: str) -> str:
    return _text(path).split("\n---\n", 1)[1]


def test_a_new_amount_leaves_another_deals_equal_figure_as_it_was() -> None:
    # Audit 2026-11-16 (issue 09): the renewal's new amount rewrote the 2025 contract's $40,000 on
    # Northwind's page and Priya's.
    write(
        [
            Change("companies/northwind.md", TWO_DEALS, _version("companies/northwind.md")),
            Change(
                "people/priya-shah.md",
                PRIYA.replace("Uncertainties", ON_PRIYA + "Uncertainties"),
                _version("people/priya-shah.md"),
            ),
        ],
        by="atlas",
        why="reading",
    )
    words = {path: _words(path) for path in ("companies/northwind.md", "people/priya-shah.md")}

    assert update_deal("companies/northwind.md#2026 renewal", why="CRM", amount=45000)

    # The words can't tell which $40,000 is the renewal's, so none of them is rewritten.
    renewal = deal_by_key("companies/northwind.md#2026 renewal")
    contract = deal_by_key("companies/northwind.md#2025 contract")
    assert (renewal and renewal.amount, contract and contract.amount) == (45000.0, 40000.0)
    assert {path: _words(path) for path in words} == words


def test_the_users_figure_reaches_a_deal_whose_page_lacks_its_uncertainties_line() -> None:
    # Audit 2026-11-16 (issue 09): the whole update was refused, so the user's figure from a card
    # never reached the deal.
    old = NORTHWIND.replace("Uncertainties: none.\n", "The pilot is for $30,000.\n")
    write(
        [Change("companies/northwind.md", old, _version("companies/northwind.md"))],
        by="atlas",
        why="reading",
        from_code=True,
    )

    assert update_deal("companies/northwind.md#Pilot", why="You said", by="user", amount=25000)

    deal = deal_by_key("companies/northwind.md#Pilot")
    assert deal is not None and deal.amount == 25000.0
    # Its words wait for the reading that gives the page its Uncertainties line.
    assert _words("companies/northwind.md").endswith("The pilot is for $30,000.\n")


def test_a_new_amount_reaches_a_deal_that_lists_one_person_twice() -> None:
    # Audit 2026-11-16 (issue 09): "a change names each file once".
    twice = "next_step: send terms, people: [people/priya-shah, people/priya-shah],"
    write(
        [
            Change(
                "companies/northwind.md",
                NORTHWIND.replace("next_step: send terms,", twice),
                _version("companies/northwind.md"),
            ),
            Change(
                "people/priya-shah.md",
                PRIYA.replace("Uncertainties: none.\n", SAID_ON_PRIYA.format("30,000")),
                _version("people/priya-shah.md"),
            ),
        ],
        by="atlas",
        why="reading",
    )

    assert update_deal("companies/northwind.md#Pilot", why="CRM", amount=42000)

    assert _text("people/priya-shah.md").endswith(SAID_ON_PRIYA.format("42,000"))


BOND = """---
kind: person
name: James Bond
handles: [james@mi6.example, +14155550199]
title: 007
updated: 2026-10-23
---

Uncertainties: none.
"""
CONTOSO = """---
kind: company
name: Contoso
deals:
  - {name: Pilot, stage: negotiating, amount: 30000, currency: USD, next_step: 1:30}
updated: 2026-10-23
---

Uncertainties: none.
"""


def _top(path: str) -> str:
    return _text(path).split("\n---\n", 1)[0]


def test_a_code_rewrite_keeps_every_field_it_does_not_change_as_written() -> None:
    # Fix brief 2026-11-16 (item 2): a rewrite read the top block with yaml.safe_load, so
    # `title: 007` came back 7, `+14155550199` lost its plus and `next_step: 1:30` read 90.
    write(
        [Change("people/james-bond.md", BOND), Change("companies/contoso.md", CONTOSO)],
        by="atlas",
        why="reading",
    )
    crm = {"account": "hubspot:1", "record": "contact:7", "owner": "user"}

    assert link_crm("people/james-bond.md", crm, why="CRM")
    linked = _top("people/james-bond.md")
    assert ("'007'" in linked, "'+14155550199'" in linked) == (True, True)

    leave_out("james@mi6.example", by="them", why="asked to stop", source="raw/2026/10/r.md")
    left = _top("people/james-bond.md")
    assert ("'007'" in left, "'+14155550199'" in left) == (True, True)

    assert update_deal("companies/contoso.md#Pilot", why="CRM", amount=45000)
    deal = deal_by_key("companies/contoso.md#Pilot")
    assert deal and (deal.amount, deal.next_step) == (45000.0, "1:30")
