"""What ties a page's subject to the rest of what Atlas holds, read from a seeded store: a
meeting's day keeps to meetings with all of its people; a meeting to come says when its brief is
written; a promise says when a draft to its person waits; a person's promises are those made to
or by them; a document's lines name a company by one of its deals (the second pass of ESO-217's
round two, from run `2026-11-18-21-16-35-19963`)."""

import sqlite3
from collections.abc import Iterator
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from atlas.api.contracts.page_suggestions import PageSubject, SuggestedPage
from atlas.api.page_grounds import ground_of
from atlas.page_ground import (
    CompanyGround,
    DocumentGround,
    MeetingGround,
    PageGround,
    RolodexGround,
)
from atlas.store.connections import save_connection
from atlas.store.db import connect
from atlas.store.write_ups import Promise
from tests.api.page_ground_seeds import (
    DANA_HANDLE,
    NOW,
    a_brief,
    a_draft,
    a_meeting,
    a_page,
    drafted,
    seed_dana,
    written_up,
)
from tests.api.rolodex_page_seeds import page

SAM_HANDLE = "sam@globex.com"


@pytest.fixture
def database(isolated_home: Path) -> Iterator[sqlite3.Connection]:
    with closing(connect()) as opened:
        save_connection(
            opened, provider="google", address="me@esoteria.ai", name="Me", scopes=(), now=1.0
        )
        yield opened


def seed_sam() -> None:
    page("people/sam-lee.md", name="Sam Lee", handles=[SAM_HANDLE], title="CTO")


def ground(
    database: sqlite3.Connection, subject: PageSubject | None, now: datetime = NOW
) -> PageGround:
    return ground_of(database, a_page(subject, "A page"), now=now)


def test_a_meeting_s_day_holds_only_the_meetings_with_all_of_its_people(
    database: sqlite3.Connection,
) -> None:
    """Live 2026-11-18 a workshop with Sofia, Luis and Hannah under way was offered "Prep my
    1:1 with Sofia", a meeting it shares one person with."""
    seed_dana()
    seed_sam()
    meeting_id = a_meeting(
        database, "Joint review", NOW + timedelta(hours=1), DANA_HANDLE, SAM_HANDLE
    )
    a_meeting(database, "Dana alone", NOW + timedelta(hours=3), DANA_HANDLE)
    a_meeting(database, "Joint follow-up", NOW + timedelta(hours=5), DANA_HANDLE, SAM_HANDLE)

    found = ground(database, PageSubject(kind="meeting", id=meeting_id))

    assert found.day.meetings == (
        "Wednesday 18 November, 3:00 pm Joint follow-up, with Dana Kim, Sam Lee",
    )
    assert isinstance(found.subject, MeetingGround)
    assert found.subject.next_meeting == found.day.meetings[0]


def test_a_meeting_to_come_says_when_atlas_already_wrote_its_brief(
    database: sqlite3.Connection,
) -> None:
    """Live 2026-11-18 the discovery call's page and the morning brief offered "Prep Kestrel
    pilot review brief", whose brief Atlas had written."""
    seed_dana()
    renewal = a_meeting(database, "Keel renewal", NOW + timedelta(hours=4), DANA_HANDLE)
    a_brief(database, "pre", renewal, "Pre-meeting brief: Keel renewal", "Dana signs.")
    written = "Wednesday 18 November, 2:00 pm Keel renewal, with Dana Kim (Atlas already wrote its"

    on_dana = ground(database, PageSubject(kind="rolodex", id="people/dana-kim.md"))
    on_a_list = ground(database, None)

    assert isinstance(on_dana.subject, RolodexGround)
    assert on_dana.subject.next_meeting.startswith(written)
    assert on_a_list.day.meetings[0].startswith(written)


def test_a_promise_of_the_user_s_says_when_a_draft_to_its_person_waits(
    database: sqlite3.Connection,
) -> None:
    """Live 2026-11-18 Dana's page offered "Draft Raj's SOC 2 email" while that draft waited on
    Needs you: the promise read open with nothing to say a draft was ready."""
    seed_dana()
    seed_sam()
    held = a_meeting(database, "Joint call", NOW - timedelta(hours=2), DANA_HANDLE, SAM_HANDLE)
    written_up(
        database,
        held,
        "## Outcome\nTerms and keys.",
        (
            Promise("user", "Dana", "Send the terms", "I'll send", None, "2026-11-20", None, None),
            Promise("user", "Sam", "Send the keys", "I'll send", None, "2026-11-20", None, None),
        ),
    )
    a_draft(database, DANA_HANDLE, "Email Dana Kim: Terms")

    found = ground(database, PageSubject(kind="meeting", id=held)).subject

    assert isinstance(found, MeetingGround)
    assert [(p.task, p.draft) for p in found.promises] == [
        ("Send the terms", drafted("Email Dana Kim: Terms")),
        ("Send the keys", ""),
    ]


def test_a_person_s_promises_are_those_made_to_or_by_them(database: sqlite3.Connection) -> None:
    """Live 2026-11-18 Raj's page offered "Draft revised terms for Dana Whitlock": the promises of
    every call he was on, Dana's among them, were his."""
    seed_dana()
    seed_sam()
    held = a_meeting(database, "Joint call", NOW - timedelta(hours=2), DANA_HANDLE, SAM_HANDLE)
    written_up(
        database,
        held,
        "## Outcome\nTerms and keys.",
        (
            Promise("user", "Dana Kim", "Send the terms", "I'll", None, None, None, None),
            Promise("theirs", "Sam", "Send the logs", "I'll", None, None, None, None),
            Promise("user", "Sam Lee", "Send the keys", "I'll", None, None, None, None),
        ),
    )

    def tasks(path: str) -> list[str]:
        found = ground(database, PageSubject(kind="rolodex", id=path)).subject
        assert isinstance(found, RolodexGround | CompanyGround)
        return [promise.task for promise in found.promises]

    assert tasks("people/sam-lee.md") == ["Send the logs", "Send the keys"]
    assert tasks("people/dana-kim.md") == ["Send the terms"]
    assert tasks("companies/keel-marine.md") == ["Send the terms"]


def test_a_document_s_lines_name_a_company_by_one_of_its_deals(
    database: sqlite3.Connection,
) -> None:
    """Live 2026-11-18 the pipeline report's "Brightwell renewal: terms owed to Dana." named no
    page, so the draft to Dana waiting on Needs you was not prepared there."""
    seed_dana()
    page(
        "companies/keel-marine.md",
        name="Keel Marine",
        domains=["keelmarine.com"],
        deals=[{"name": "Keel renewal", "stage": "negotiating"}],
    )
    a_draft(database, DANA_HANDLE, "Email Dana Kim: Terms")
    report = a_brief(database, "morning", None, "Pipeline", "Keel renewal: terms owed to Dana.")

    found = ground_of(
        database,
        SuggestedPage(
            kind="document",
            title="Pipeline",
            lines=["Keel renewal: terms owed to Dana."],
            subject=PageSubject(kind="document", id=report),
        ),
        now=NOW,
    ).subject

    assert isinstance(found, DocumentGround)
    assert [person.name for person in found.people] == ["Keel Marine"]
    assert f"Draft waiting on Needs you: {drafted('Email Dana Kim: Terms')}" in found.prepared
