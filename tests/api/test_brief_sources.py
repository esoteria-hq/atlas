"""A brief shows what it was written from (`.scratch/documents/spec.md`): what its run actually
opened, each named the way the user knows it (a Rolodex page by its name), never an id or a path
and never the model's words. Search hits are skimmed, not read, a source note is the email or
meeting it notes rather than a source of its own, and a read that didn't finish read nothing."""

import json
from datetime import UTC, datetime

from atlas import config
from atlas.store.rolodex_pages import Change, write
from tests.api.document_records import brief
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock

WROTE = datetime(2026, 10, 9, 1, 0, tzinfo=UTC)


def a_brief(*reads: tuple[str, object, bool]) -> str:
    """A morning brief whose run made `reads` (tool, answer, finished), in order; its id."""
    return brief("morning", for_date="2026-10-09", at=WROTE, reads=reads)


THREAD = {
    "account": "dana@northwind.com",
    "thread_id": "t-acme-1",
    "subject": "Re: Acme renewal",
    "messages": [{"message_id": "m1", "from": "Priya Shah", "date": "2026-10-06"}],
}
CALENDAR = {
    "events": [
        {
            "event_id": "e-globex",
            "title": "Globex renewal call",
            "start": "2026-10-09T09:00:00+00:00",
            "all_day": False,
        }
    ]
}
PRIYA = """---
kind: person
name: Priya Shah
handles: [priya@acme.com]
company: companies/acme
updated: 2026-10-08
---

Uncertainties: none.
"""
ACME = "---\nkind: company\nname: Acme\nupdated: 2026-10-08\n---\n\nUncertainties: none.\n"


def page(path: str) -> dict[str, str]:
    """What rolodex_read answers for `path`."""
    return {"path": path, "version": "v1", "text": "…", "message": f"Read {path}."}


def rolodex() -> None:
    write(
        [Change("people/priya-shah.md", PRIYA), Change("companies/acme.md", ACME)],
        by="atlas",
        why="reading",
    )


SEARCH = {"threads": [{"thread_id": "t-skimmed", "subject": "Lunch on Friday?"}]}


def test_a_brief_shows_what_its_run_opened_by_name_never_an_id_or_a_search_hit(
    rpc: Rpc, clock: MovableClock
) -> None:
    config.save_rep_timezone("Asia/Kolkata")
    clock.now = WROTE
    rolodex()
    brief = a_brief(
        ("SearchEmailThreads", SEARCH, True),
        ("ReadEmailThread", THREAD, True),
        ("ReadEmailThread", THREAD, True),  # read twice, one source
        ("ListCalendarEvents", CALENDAR, True),
        ("ReadRolodexFile", page("people/priya-shah.md"), True),
        ("ReadRolodexFile", page("raw/2026/10/gm-18c2.md"), True),
        ("ReadRolodexFile", page("companies/acme.md"), True),
        ("ReadRolodexFile", page("people/gone.md"), True),
        ("ReadEmailThread", {**THREAD, "subject": "Half read"}, False),
    )
    opened = rpc.call("document.get", {"id": brief})["document"]
    assert opened["sources"] == [
        {"title": "Re: Acme renewal", "detail": "Priya Shah"},
        {"title": "Globex renewal call", "detail": "Fri 9 Oct, 2:30 pm"},
        {"title": "Priya Shah", "detail": "Acme"},
        {"title": "Acme", "detail": ""},
    ]
    assert opened["more_sources"] == 0
    assert "t-acme-1" not in json.dumps(opened["sources"])
    assert ".md" not in json.dumps(opened["sources"])


def test_the_list_carries_a_briefs_first_sources_and_how_many_more(
    rpc: Rpc, clock: MovableClock
) -> None:
    config.save_rep_timezone("Asia/Kolkata")
    clock.now = WROTE
    rolodex()
    brief = a_brief(
        ("ReadEmailThread", THREAD, True),
        ("ListCalendarEvents", CALENDAR, True),
        ("ReadRolodexFile", page("people/priya-shah.md"), True),
        ("ReadRolodexFile", page("companies/acme.md"), True),
    )
    (listed,) = [doc for doc in rpc.call("document.list")["documents"] if doc["id"] == brief]
    assert [source["title"] for source in listed["sources"]] == [
        "Re: Acme renewal",
        "Globex renewal call",
        "Priya Shah",
    ]
    assert listed["more_sources"] == 1


def test_a_brief_whose_run_opened_nothing_has_no_sources(rpc: Rpc, clock: MovableClock) -> None:
    clock.now = WROTE
    brief = a_brief(("SearchEmailThreads", SEARCH, True))
    opened = rpc.call("document.get", {"id": brief})["document"]
    assert (opened["sources"], opened["more_sources"]) == ([], 0)
