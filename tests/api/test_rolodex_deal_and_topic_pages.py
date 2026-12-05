"""Deal pages and Topic pages over /ws as the app reads them: each on a list of its own beside
People and Companies, a deal page read with its stage, amount and close from its company's entry
(their one home), and a topic page with its people and companies
(docs/adr/2026-11-26-deals-and-topics-get-rolodex-pages.md)."""

from typing import Any

import pytest

from atlas.store.rolodex_pages import Change, write
from atlas.store.rolodex_people import update_deal
from tests.api.rpc import Rpc

type Json = dict[str, Any]

PRIYA = """---
kind: person
name: Priya Shah
handles: [priya@northwind.com]
company: companies/northwind
title: VP Sales
relationship: client
updated: 2026-11-26
---

# Priya Shah

In [[deals/northwind-pilot]] and [[topics/series-a-fundraise]].

Uncertainties: none.
"""
NORTHWIND = """---
kind: company
name: Northwind
deals:
  - {name: Northwind pilot, stage: negotiating, amount: 30000, currency: USD, close: 2026-12-15,
     people: [people/priya-shah], page: deals/northwind-pilot}
updated: 2026-11-26
---

# Northwind

Buying [[deals/northwind-pilot]].

Uncertainties: none.
"""
PILOT = """---
kind: deal
name: Northwind pilot
company: companies/northwind
deal: Northwind pilot
people: [people/priya-shah]
updated: 2026-11-26
---

# Northwind pilot

[[people/priya-shah]] asked for 50 seats; it is in negotiation at thirty thousand dollars.

Uncertainties: none.
"""
FUNDRAISE = """---
kind: topic
name: Series A fundraise
people: [people/priya-shah]
companies: [companies/northwind]
updated: 2026-11-26
---

# Series A fundraise

[[people/priya-shah]] offered a reference call.

Uncertainties: none.
"""


@pytest.fixture(autouse=True)
def rolodex() -> None:
    write(
        [
            Change("people/priya-shah.md", PRIYA),
            Change("companies/northwind.md", NORTHWIND),
            Change("deals/northwind-pilot.md", PILOT),
            Change("topics/series-a-fundraise.md", FUNDRAISE),
        ],
        by="atlas",
        why="reading",
    )


def _deal(stage: str = "negotiating") -> Json:
    return {
        "name": "Northwind pilot",
        "stage": stage,
        "crm_stage": None,
        "amount": 30000.0,
        "currency": "USD",
        "close": "2026-12-15",
        "people": [{"path": "people/priya-shah.md", "name": "Priya Shah"}],
        "page": "deals/northwind-pilot.md",
    }


def test_deals_and_topics_each_have_a_list_of_their_own(rpc: Rpc) -> None:
    listed = rpc.call("rolodex.pages")

    [deal] = rpc.call("rolodex.pages", {"tab": "deals"})["pages"]
    [topic] = rpc.call("rolodex.pages", {"tab": "topics"})["pages"]
    assert (deal["path"], deal["kind"], deal["name"]) == (
        "deals/northwind-pilot.md",
        "deal",
        "Northwind pilot",
    )
    assert (deal["company"], deal["company_name"]) == ("companies/northwind.md", "Northwind")
    assert deal["deal"] == _deal()
    assert deal["open_deal"] == {
        "name": "Northwind pilot",
        "amount": 30000.0,
        "currency": "USD",
        "stage": "negotiating",
        "close": "2026-12-15",
        "last_touch": None,
    }
    assert (deal["shown_on"], deal["tab"]) == (["deals"], None)
    assert (topic["path"], topic["kind"], topic["shown_on"]) == (
        "topics/series-a-fundraise.md",
        "topic",
        ["topics"],
    )
    assert topic["deal"] is None
    priya = [{"path": "people/priya-shah.md", "name": "Priya Shah"}]
    assert (deal["people"], topic["people"]) == (priya, priya)
    assert [p["path"] for p in listed["pages"]] == ["people/priya-shah.md"]
    assert listed["pages"][0]["people"] == []
    counts = {each["tab"]: each["count"] for each in listed["counts"]}
    assert (counts["deals"], counts["topics"], counts["all"], counts["companies"]) == (1, 1, 1, 1)


def test_a_deal_page_reads_its_stage_from_its_companys_entry(rpc: Rpc) -> None:
    update_deal("companies/northwind.md#Northwind pilot", why="the CRM", stage="won")

    page = rpc.call("rolodex.page", {"path": "deals/northwind-pilot.md"})["page"]

    assert page["entry"]["deal"] == _deal("won")
    assert page["entry"]["open_deal"] is None
    assert page["deals"] == []
    assert [(p["path"], p["name"], p["title"]) for p in page["people"]] == [
        ("people/priya-shah.md", "Priya Shah", "VP Sales")
    ]
    assert page["companies"] == [{"path": "companies/northwind.md", "name": "Northwind"}]
    assert page["sections"][0]["heading"] == "About the deal"


def test_a_topic_page_reads_with_its_people_and_companies(rpc: Rpc) -> None:
    page = rpc.call("rolodex.page", {"path": "topics/series-a-fundraise.md"})["page"]

    assert page["entry"]["kind"] == "topic"
    assert [p["path"] for p in page["people"]] == ["people/priya-shah.md"]
    assert page["companies"] == [{"path": "companies/northwind.md", "name": "Northwind"}]
    assert page["sections"][0]["heading"] == "About the topic"


def test_a_company_page_links_each_deal_to_its_deal_page(rpc: Rpc) -> None:
    company = rpc.call("rolodex.page", {"path": "companies/northwind.md"})["page"]
    priya = rpc.call("rolodex.page", {"path": "people/priya-shah.md"})["page"]

    assert company["deals"] == [_deal()]
    assert [link["path"] for link in company["links_to"]] == [
        "deals/northwind-pilot.md",
        "people/priya-shah.md",
    ]
    assert {link["path"] for link in priya["links_to"]} >= {
        "deals/northwind-pilot.md",
        "topics/series-a-fundraise.md",
    }
    assert {link["path"] for link in priya["linked_from"]} == {
        "companies/northwind.md",
        "deals/northwind-pilot.md",
        "topics/series-a-fundraise.md",
    }
