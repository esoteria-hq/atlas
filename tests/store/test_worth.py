"""What work is worth, worked out from the deals on the Rolodex's company pages: reaching someone
on an open deal with an amount is worth that deal (the largest of several), in its book (Grow for
new business, Save for a renewal, an expansion or a company with a won deal), with how it was
worked out and where the amount was read; no open deal with an amount is worth nothing, never a
guess."""

from datetime import UTC, datetime
from typing import Any

import pytest
import yaml

from atlas.store.rolodex_pages import Change, read, write
from atlas.store.worth import book_of, people_reached, worth_of_deal, worth_of_people

PRIYA = "people/priya-shah.md"
LEO = "people/leo-park.md"
NOTE = "raw/2026/10/hs-18273645.md"


def page(path: str, **fields: Any) -> None:
    """Write a page whose top block is `fields`, as a reading would, over any page there."""
    fields = {"kind": "person" if path.startswith("people/") else "company", **fields}
    top = yaml.safe_dump({**fields, "updated": "2026-10-23"}, sort_keys=False)
    now = read(path)
    text = f"---\n{top}---\n\n# {fields['name']}\n\nUncertainties: none.\n"
    if now is None or now.text != text:
        write([Change(path, text, now.version if now else None)], by="atlas", why="reading")


def acme(*deals: dict[str, Any]) -> None:
    page("companies/acme.md", name="Acme", deals=list(deals))


def deal(name: str, people: list[str], amount: float | None, **more: Any) -> dict[str, Any]:
    on = [p.removesuffix(".md") for p in people]
    priced = {"amount": amount, "currency": more.pop("currency", "USD")} if amount else {}
    return {"name": name, "stage": "contacted", "people": on, **priced, **more}


@pytest.fixture(autouse=True)
def people() -> None:
    page(PRIYA, name="Priya Shah", handles=["priya@acme.com", "+1 (415) 555-0134"])
    page(LEO, name="Leo Park", handles=["leo@acme.com"])


@pytest.mark.parametrize(
    ("name", "crm_stage", "customer", "book"),
    [
        ("Acme pilot", "Proposal", False, "grow"),
        ("Acme pilot", None, False, "grow"),
        ("Acme 2027 renewal", "Proposal", False, "save"),
        ("Acme pilot", "Renewal negotiation", False, "save"),
        ("Acme seat expansion", None, False, "save"),
        ("Acme upsell", None, False, "save"),
        ("Acme EU rollout", "Contract sent", True, "save"),
    ],
)
def test_a_deals_book_is_save_for_keeping_a_customer_and_grow_for_new_business(
    name: str, crm_stage: str | None, customer: bool, book: str
) -> None:
    assert book_of(name, crm_stage, customer=customer) == book


def test_reaching_someone_on_an_open_deal_is_worth_that_deal_read_from_its_source_note() -> None:
    write(
        [Change(NOTE, "# HubSpot deal 18273645\n\nAmount: 40,000 USD, stage Proposal.\n")],
        by="atlas",
        why="reading",
    )
    acme(deal("Acme pilot", [PRIYA], 40_000, crm_stage="Proposal", source=NOTE))

    worth = worth_of_people([PRIYA])

    assert worth is not None
    assert (worth.deal_id, worth.amount_cents, worth.currency, worth.book) == (
        "companies/acme.md#Acme pilot",
        4_000_000,
        "USD",
        "grow",
    )
    assert worth.basis == "Acme pilot"
    today = datetime.now(UTC)
    assert worth.how == (
        "Acme's open deal, $40,000 at Proposal, read from HubSpot deal 18273645 on"
        f" {today.day} {today:%b}"
    )
    assert worth.source == "HubSpot deal 18273645"


def test_a_deal_with_no_source_note_is_read_from_its_crm_link_else_from_nowhere() -> None:
    crm = {"account": "hubspot:1", "record": "deal:4", "owner": "user"}
    acme(deal("Acme pilot", [PRIYA], 40_000, crm=crm), deal("Acme Berlin", [LEO], 9_000))

    linked, unsaid = worth_of_people([PRIYA]), worth_of_people([LEO])

    assert linked is not None and unsaid is not None
    assert (linked.source, linked.how) == (
        "your CRM",
        "Acme's open deal, $40,000 at Contacted, read from your CRM",
    )
    assert (unsaid.source, unsaid.how) == (None, "Acme's open deal, $9,000 at Contacted")


def test_of_several_open_deals_the_largest_is_the_worth() -> None:
    acme(deal("Acme pilot", [PRIYA], 40_000), deal("Acme 2027 renewal", [LEO], 120_000))

    worth = worth_of_people([PRIYA, LEO])

    assert worth is not None
    assert (worth.deal_id, worth.book, worth.basis) == (
        "companies/acme.md#Acme 2027 renewal",
        "save",
        "Acme 2027 renewal",
    )


def test_someone_on_no_deal_by_name_reaches_their_companys_open_deal() -> None:
    page("people/sam-lee.md", name="Sam Lee", handles=["sam@acme.com"], company="companies/acme")
    acme(deal("Acme pilot", [PRIYA], 40_000))

    worth = worth_of_people(people_reached(["sam@acme.com"]))

    assert worth is not None and worth.deal_id == "companies/acme.md#Acme pilot"


def test_no_open_deal_with_an_amount_is_worth_nothing() -> None:
    assert worth_of_people([PRIYA]) is None
    acme(deal("Acme pilot", [PRIYA], None))
    assert worth_of_people([PRIYA]) is None
    assert worth_of_people([]) is None


def test_a_closed_deal_is_worth_nothing_and_makes_the_next_one_save() -> None:
    acme({**deal("Acme pilot", [PRIYA], 40_000), "stage": "won"})
    assert worth_of_people([PRIYA]) is None

    acme(
        {**deal("Acme pilot", [PRIYA], 40_000), "stage": "won"},
        deal("Acme EU rollout", [PRIYA], 90_000),
    )
    worth = worth_of_deal("companies/acme.md#Acme EU rollout")

    assert worth is not None
    assert worth.book == "save"
    assert worth_of_deal("companies/acme.md#Acme pilot") is None


def test_an_old_rolodex_deal_id_names_no_deal() -> None:
    acme(deal("Acme pilot", [PRIYA], 40_000))
    assert worth_of_deal("d_0123456789abcdef") is None


def test_a_deal_in_another_currency_keeps_its_currency() -> None:
    acme(deal("Acme Berlin", [PRIYA], 12_000, currency="EUR"))

    worth = worth_of_people([PRIYA])

    assert worth is not None
    assert (worth.amount_cents, worth.currency) == (1_200_000, "EUR")
    assert "€12,000 at Contacted" in worth.how


def test_a_dollar_deal_is_preferred_to_a_larger_number_in_another_currency() -> None:
    acme(
        deal("Acme Tokyo", [PRIYA], 9_000_000, currency="JPY"),
        deal("Acme pilot", [PRIYA], 40_000),
    )

    worth = worth_of_people([PRIYA])

    assert worth is not None
    assert (worth.deal_id, worth.currency) == ("companies/acme.md#Acme pilot", "USD")


def test_with_no_dollar_deal_amounts_are_compared_only_within_the_newest_deals_currency() -> None:
    # On one page the deal listed last is the newest.
    acme(
        deal("Acme Tokyo", [PRIYA], 9_000_000, currency="JPY"),
        deal("Acme Berlin", [PRIYA], 12_000, currency="EUR"),
        deal("Acme Munich", [PRIYA], 8_000, currency="EUR"),
    )

    worth = worth_of_people([PRIYA])

    assert worth is not None
    assert (worth.deal_id, worth.currency) == ("companies/acme.md#Acme Berlin", "EUR")


def test_people_reached_are_found_by_address_and_by_phone() -> None:
    assert people_reached(["Priya@Acme.com", "nobody@else.com"]) == [PRIYA]
    assert people_reached(["+1 415 555 0134", "4155550134"]) == [PRIYA]
    assert people_reached(["Priya Shah", "+44 20 7946 0000"]) == []
