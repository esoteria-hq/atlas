"""Deal pages and Topic pages through the page store's public functions: a deal with a story kept
as its own page beside its company's `deals` entry, which stays the one home of its stage, amount
and close date; and work several people share kept as a topic page linking them
(docs/adr/2026-11-26-deals-and-topics-get-rolodex-pages.md)."""

import datetime
import sqlite3
import subprocess
from collections.abc import Mapping
from typing import cast

import pytest

from atlas.store import rolodex_forgotten as forgotten
from atlas.store import rolodex_pages
from atlas.store.rolodex_forget import forget
from atlas.store.rolodex_history import history
from atlas.store.rolodex_pages import Change, Refused, links, listed, read, search, write
from atlas.store.rolodex_people import deal_by_key, update_deal, with_top_block

COMPANY = """---
kind: company
name: Northwind
deals:
  - {name: Northwind pilot, stage: negotiating, amount: 30000, currency: USD, close: 2026-12-15,
     people: [people/priya-shah], page: deals/northwind-pilot}
updated: 2026-11-26
---

# Northwind

Buying the pilot: [[deals/northwind-pilot]].

Uncertainties: none.
"""

DEAL = """---
kind: deal
name: Northwind pilot
company: companies/northwind
deal: Northwind pilot
people: [people/priya-shah, people/raj-mehta]
updated: 2026-11-26
---

# Northwind pilot

[[people/priya-shah]] asked for a 50-seat pilot; [[people/raj-mehta]] signs off. It is in
negotiation at thirty thousand dollars, closing mid-December.

Uncertainties: whether Raj's sign-off needs finance too.
"""

TOPIC = """---
kind: topic
name: Series A fundraise
people: [people/priya-shah, people/omar-haddad]
companies: [companies/northwind]
updated: 2026-11-26
---

# Series A fundraise

[[people/omar-haddad]] leads the round; [[people/priya-shah]] offered a reference call.

Uncertainties: none.
"""


def _write(*changes: tuple[str, str]) -> None:
    write([Change(path, text) for path, text in changes], by="atlas", why="reading")


def test_a_deal_page_is_kept_listed_and_linked_with_its_company_and_people() -> None:
    _write(("companies/northwind.md", COMPANY), ("deals/northwind-pilot.md", DEAL))

    page = read("deals/northwind-pilot.md")
    assert page is not None and page.top is not None
    assert (page.top.kind, page.top.name) == ("deal", "Northwind pilot")
    assert [p.path for p in listed("deal")] == ["deals/northwind-pilot.md"]
    assert links("deals/northwind-pilot.md")[0] == [
        "companies/northwind.md",
        "people/priya-shah.md",
        "people/raj-mehta.md",
    ]
    assert links("companies/northwind.md")[0] == [
        "deals/northwind-pilot.md",
        "people/priya-shah.md",
    ]
    assert links("people/raj-mehta.md")[1] == ["deals/northwind-pilot.md"]
    assert [hit.page.path for hit in search("sign-off").hits] == ["deals/northwind-pilot.md"]


def test_a_topic_page_is_kept_listed_and_linked_with_its_people_and_companies() -> None:
    _write(("topics/series-a-fundraise.md", TOPIC))

    page = read("topics/series-a-fundraise.md")
    assert page is not None and page.top is not None
    assert (page.top.kind, page.top.name) == ("topic", "Series A fundraise")
    assert [p.path for p in listed("topic")] == ["topics/series-a-fundraise.md"]
    assert links("topics/series-a-fundraise.md")[0] == [
        "companies/northwind.md",
        "people/omar-haddad.md",
        "people/priya-shah.md",
    ]
    assert links("people/omar-haddad.md")[1] == ["topics/series-a-fundraise.md"]


def test_a_page_linking_a_deal_or_topic_page_is_linked_to_it() -> None:
    _write(("topics/series-a-fundraise.md", TOPIC))
    person = (
        "---\nkind: person\nname: Dana Cole\nupdated: 2026-11-26\n---\n\n# Dana Cole\n\n"
        "Advises on [[topics/series-a-fundraise]].\n\nUncertainties: none.\n"
    )

    _write(("people/dana-cole.md", person))

    assert links("topics/series-a-fundraise.md")[1] == ["people/dana-cole.md"]


@pytest.mark.parametrize("field", ["stage: won", "amount: 30000", "close: 2026-12-15"])
def test_a_deal_page_keeps_no_second_copy_of_its_entrys_figures(field: str) -> None:
    bad = DEAL.replace("updated:", f"{field}\nupdated:")

    with pytest.raises(Refused, match="stays in its company page's deals entry"):
        _write(("companies/northwind.md", COMPANY), ("deals/northwind-pilot.md", bad))


def test_a_deal_page_needs_its_company_and_its_entrys_name() -> None:
    bad = DEAL.replace("company: companies/northwind\ndeal: Northwind pilot\n", "")

    with pytest.raises(Refused, match="company is required") as refused:
        _write(("deals/northwind-pilot.md", bad))
    assert "deal is required" in str(refused.value)


def test_a_deal_page_naming_an_entry_its_company_lacks_is_refused() -> None:
    bad = DEAL.replace("deal: Northwind pilot", "deal: Northwind expansion")

    with pytest.raises(Refused, match="no deal named 'Northwind expansion'"):
        _write(("companies/northwind.md", COMPANY), ("deals/northwind-pilot.md", bad))


def test_a_new_deal_page_needs_its_entry_to_link_it() -> None:
    unlinked = COMPANY.replace(", page: deals/northwind-pilot", "")

    with pytest.raises(Refused, match="page: deals/northwind-pilot"):
        _write(("companies/northwind.md", unlinked), ("deals/northwind-pilot.md", DEAL))


def test_a_deal_entrys_page_is_a_deal_pages_path() -> None:
    bad = COMPANY.replace("page: deals/northwind-pilot", "page: topics/northwind-pilot")

    with pytest.raises(Refused, match=r"deals\[0\].page is a deal page's path"):
        _write(("companies/northwind.md", bad))


def test_a_topics_people_and_companies_are_their_pages_paths() -> None:
    bad = TOPIC.replace("companies: [companies/northwind]", "companies: [people/priya-shah]")

    with pytest.raises(Refused, match="companies are company pages' paths"):
        _write(("topics/series-a-fundraise.md", bad))


def test_a_deal_page_goes_with_its_forgotten_company_and_a_topic_page_stays() -> None:
    _write(
        ("companies/northwind.md", COMPANY),
        ("deals/northwind-pilot.md", DEAL),
        ("topics/series-a-fundraise.md", TOPIC),
    )

    forget(lines=[], pages=["companies/northwind.md"], why="the user asked")

    assert read("deals/northwind-pilot.md") is None
    topic = read("topics/series-a-fundraise.md")
    assert topic is not None and topic.top is not None
    assert topic.top.fields["companies"] == []


def test_a_forgotten_topic_page_stays_forgotten_and_is_no_dont_relearn_marker(
    database: sqlite3.Connection,
) -> None:
    mark = forgotten.of_page(TOPIC, "topics/series-a-fundraise.md")
    assert mark is not None
    forgotten.mark(database, [mark], now=3_000.0)

    assert forgotten.markers(database) == []
    assert forgotten.forgotten_words(database) == []
    with pytest.raises(Refused, match="The user said to forget Series A fundraise"):
        _write(("topics/series-a-fundraise.md", TOPIC))


def test_a_forgotten_deal_page_stays_forgotten(database: sqlite3.Connection) -> None:
    mark = forgotten.of_page(DEAL, "deals/northwind-pilot.md")
    assert mark is not None
    _write(("companies/northwind.md", COMPANY))
    forgotten.mark(database, [mark], now=3_000.0)

    with pytest.raises(Refused, match="The user said to forget Northwind pilot"):
        _write(("deals/northwind-pilot.md", DEAL))


def test_a_deal_names_its_deal_page() -> None:
    _write(("companies/northwind.md", COMPANY), ("deals/northwind-pilot.md", DEAL))

    deal = deal_by_key("companies/northwind.md#Northwind pilot")

    assert deal is not None and deal.page == "deals/northwind-pilot.md"


TWO_DEALS = COMPANY.replace(
    "deals:\n",
    "deals:\n  - {name: Northwind EU rollout, stage: contacted, amount: 8000, currency: EUR}\n",
)


def test_a_deals_history_holds_the_change_to_its_figures_on_its_companys_entry() -> None:
    _write(("companies/northwind.md", COMPANY), ("deals/northwind-pilot.md", DEAL))

    update_deal(
        "companies/northwind.md#Northwind pilot",
        why="CRM: the Northwind pilot moved to Contract sent",
        stage="negotiating",
        crm_stage="Contract sent",
        amount=45000,
    )

    assert [change.why for change in history("deals/northwind-pilot.md")] == [
        "CRM: the Northwind pilot moved to Contract sent",
        "reading",
    ]


def test_a_deals_history_leaves_out_another_deals_change_and_its_companys_words() -> None:
    _write(("companies/northwind.md", TWO_DEALS), ("deals/northwind-pilot.md", DEAL))
    company = read("companies/northwind.md")
    assert company is not None
    said_again = TWO_DEALS.replace("# Northwind", "# Northwind\n\nTheir EU team is bigger.")
    write(
        [Change("companies/northwind.md", said_again, company.version)], by="atlas", why="reading"
    )

    update_deal(
        "companies/northwind.md#Northwind EU rollout",
        why="CRM: the EU rollout replied",
        stage="replied",
    )

    assert [change.why for change in history("deals/northwind-pilot.md")] == ["reading"]
    assert [change.why for change in history("companies/northwind.md")] == [
        "CRM: the EU rollout replied",
        "reading",
        "reading",
    ]


def test_a_close_rewritten_the_same_day_makes_no_row_on_its_deal_page() -> None:
    _write(
        ("companies/northwind.md", _written(PILOT_ENTRY)),
        ("deals/northwind-pilot.md", _pilot_page()),
    )
    page = read("companies/northwind.md")
    assert page is not None
    spelled = page.text.replace("  close: 2026-12-15", "  close: '2026-12-15'")
    write([Change("companies/northwind.md", spelled, page.version)], by="atlas", why="reading")

    assert [change.why for change in history("deals/northwind-pilot.md")] == ["reading"]


def test_a_fields_change_its_deal_page_does_not_draw_makes_no_row() -> None:
    _write(
        ("companies/northwind.md", _written(PILOT_ENTRY)),
        ("deals/northwind-pilot.md", _pilot_page()),
    )
    page = read("companies/northwind.md")
    assert page is not None
    stepped = page.text.replace(
        "  close: 2026-12-15",
        "  close: 2026-12-15\n  next_step: send terms\n  source: raw/2026/11/x.md",
    )
    write([Change("companies/northwind.md", stepped, page.version)], by="atlas", why="reading")

    assert [change.why for change in history("deals/northwind-pilot.md")] == ["reading"]


def test_a_deals_history_reads_its_companys_commits_in_one_stream(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _write(("companies/northwind.md", COMPANY), ("deals/northwind-pilot.md", DEAL))
    for n, stage in enumerate(["contacted", "replied", "meeting"] * 7, start=1):
        page = read("companies/northwind.md")
        assert page is not None
        moved = COMPANY.replace("stage: negotiating", f"stage: {stage}")
        write([Change("companies/northwind.md", moved, page.version)], by="atlas", why=f"move {n}")
    calls: list[object] = []
    real = subprocess.run

    def counted(*args: object, **kwargs: object) -> subprocess.CompletedProcess[bytes]:
        calls.append(args)
        return cast("subprocess.CompletedProcess[bytes]", real(*args, **kwargs))  # pyright: ignore[reportCallIssue, reportArgumentType] - the real run takes what `git` gives it

    monkeypatch.setattr(rolodex_pages.subprocess, "run", counted)

    history("deals/northwind-pilot.md")

    assert len(calls) == 2, calls  # one git log, and one cat-file stream


PILOT_ENTRY = {
    "name": "Northwind pilot",
    "stage": "negotiating",
    "amount": 30000,
    "currency": "USD",
    "close": datetime.date(2026, 12, 15),
    "page": "deals/northwind-pilot",
}
RENEWAL_ENTRY = {
    "name": "Northwind renewal",
    "stage": "contacted",
    "amount": 5000,
    "currency": "USD",
}
PILOT_STORY = "\n# Northwind pilot\n\nUncertainties: none.\n"


def _written(*deals: Mapping[str, object]) -> str:
    """A company page as the engine's writer dumps it (`with_top_block`): a list's dash at the
    page's own left margin, which a hand-written indented block never is."""
    fields: dict[str, object] = {"kind": "company", "name": "Northwind", "deals": list(deals)}
    return with_top_block(
        fields | {"updated": "2026-11-26"}, "\n# Northwind\n\nUncertainties: none.\n"
    )


def _pilot_page() -> str:
    return with_top_block(
        {
            "kind": "deal",
            "name": "Northwind pilot",
            "company": "companies/northwind",
            "deal": "Northwind pilot",
            "updated": "2026-11-26",
        },
        PILOT_STORY,
    )


def _spaced(page: str, where: str) -> str:
    """`page` with a blank line added at `where`: between two deals, or right after `deals:`."""
    if where == "between":
        return page.replace("\n- name: Northwind renewal", "\n\n- name: Northwind renewal")
    return page.replace("deals:\n", "deals:\n\n")


def test_each_figure_change_through_the_engine_writer_makes_its_row_once() -> None:
    _write(
        ("companies/northwind.md", _written(PILOT_ENTRY)),
        ("deals/northwind-pilot.md", _pilot_page()),
    )

    update_deal(
        "companies/northwind.md#Northwind pilot",
        why="CRM: the Northwind pilot moved to Contract sent",
        stage="meeting",
        crm_stage="Contract sent",
    )
    update_deal(
        "companies/northwind.md#Northwind pilot",
        why="CRM: the Northwind pilot closes on 15 January",
        close=datetime.date(2027, 1, 15),
    )
    update_deal(
        "companies/northwind.md#Northwind pilot",
        why="CRM: the Northwind pilot went up to $45,000",
        amount=45000,
    )

    assert [change.why for change in history("deals/northwind-pilot.md")] == [
        "CRM: the Northwind pilot went up to $45,000",
        "CRM: the Northwind pilot closes on 15 January",
        "CRM: the Northwind pilot moved to Contract sent",
        "reading",
    ]


def test_a_blank_line_between_a_companys_deals_hides_no_entry_below_it() -> None:
    page = _spaced(_written(RENEWAL_ENTRY, PILOT_ENTRY), "between")
    _write(("companies/northwind.md", page), ("deals/northwind-pilot.md", _pilot_page()))

    update_deal(
        "companies/northwind.md#Northwind pilot",
        why="CRM: the Northwind pilot moved to Contract sent",
        stage="meeting",
    )

    assert [change.why for change in history("deals/northwind-pilot.md")] == [
        "CRM: the Northwind pilot moved to Contract sent",
        "reading",
    ]


def test_a_blank_line_right_after_deals_hides_no_entry_below_it() -> None:
    page = _spaced(_written(RENEWAL_ENTRY, PILOT_ENTRY), "after")
    _write(("companies/northwind.md", page), ("deals/northwind-pilot.md", _pilot_page()))

    update_deal(
        "companies/northwind.md#Northwind renewal",
        why="CRM: the Northwind renewal replied",
        stage="replied",
    )
    update_deal(
        "companies/northwind.md#Northwind pilot",
        why="CRM: the Northwind pilot moved to Contract sent",
        stage="meeting",
    )

    assert [change.why for change in history("deals/northwind-pilot.md")] == [
        "CRM: the Northwind pilot moved to Contract sent",
        "reading",
    ]
