"""The ground of a page with a subject, read from a seeded store: its day holds only what touches
the subject; what Atlas already prepared for it is said as prepared; a meeting says whether it is
to come, under way or over; a promise says whose it is and where it stands; a company carries its
deals, its people and what names any of them; memory goes as its words alone (the round-two
patterns of ESO-217's verdict, `.full-send/2026-11-18-1830/corpus/core-verdict.md`)."""

import sqlite3
from collections.abc import Iterator
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from atlas.api.contracts.page_suggestions import PageSubject, SuggestedPage
from atlas.api.page_grounds import ground_of
from atlas.card_kinds import CardKind
from atlas.memory import rep_word
from atlas.page_ground import (
    CompanyGround,
    DealFact,
    DocumentGround,
    MeetingGround,
    PageGround,
    PromiseFact,
    RolodexGround,
    keyed,
)
from atlas.store import approvals
from atlas.store.connections import save_connection
from atlas.store.db import connect
from atlas.store.write_ups import Promise
from tests.api.document_records import work
from tests.api.page_ground_seeds import (
    DANA_HANDLE,
    NOW,
    a_brief,
    a_draft,
    a_meeting,
    a_page,
    drafted,
    item_due,
    seed_dana,
    written_up,
)
from tests.api.rolodex_page_seeds import page

SAM_HANDLE = "sam@globex.com"
DANA_PAGE = PageSubject(kind="rolodex", id="people/dana-kim.md")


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


def seed_a_day_with_dana_and_sam(database: sqlite3.Connection) -> None:
    seed_dana()
    seed_sam()
    a_meeting(database, "Keel renewal", NOW + timedelta(hours=4), DANA_HANDLE)
    a_meeting(database, "Globex sync", NOW + timedelta(hours=5), SAM_HANDLE)
    item_due(database, "Send Dana Kim the renewal terms.", NOW - timedelta(hours=2))
    item_due(database, "Send Sam the API keys.", NOW + timedelta(hours=3), (SAM_HANDLE,))
    a_draft(database, DANA_HANDLE, "Email Dana Kim: Terms")
    a_draft(database, SAM_HANDLE, "Email Sam Lee: Keys")
    keel = a_meeting(database, "Keel kickoff", NOW - timedelta(days=1), DANA_HANDLE)
    a_brief(database, "post", keel, "Post-meeting brief: Keel kickoff", "Dana wants terms.")
    globex = a_meeting(database, "Globex kickoff", NOW - timedelta(days=1), SAM_HANDLE)
    a_brief(database, "post", globex, "Post-meeting brief: Globex kickoff", "Sam wants keys.")


def test_a_subject_page_s_day_holds_only_what_touches_its_subject(
    database: sqlite3.Connection,
) -> None:
    """Live 2026-11-18 the stand-up where nothing was discussed got three chips from the day:
    another meeting, a draft for Brightwell and a 1:1."""
    seed_a_day_with_dana_and_sam(database)

    found = ground(database, DANA_PAGE)

    day = found.day
    assert day.of_the_subject
    assert day.meetings == ("Wednesday 18 November, 2:00 pm Keel renewal, with Dana Kim",)
    assert day.unread == ("Keel kickoff",)
    # What waits for her is in her own ground as prepared, and the item due that names her is
    # among the Open items naming her: neither is said twice.
    assert day.needs_you == ()
    assert day.due == ()
    assert isinstance(found.subject, RolodexGround)
    assert found.subject.prepared == (
        f"Draft waiting on Needs you: {drafted('Email Dana Kim: Terms')}",
    )
    assert found.subject.open_items == (
        "Send Dana Kim the renewal terms. Atlas's next step: Do it. (overdue)",
    )


def test_a_list_page_s_day_is_the_whole_day(database: sqlite3.Connection) -> None:
    seed_a_day_with_dana_and_sam(database)

    day = ground(database, None).day

    assert not day.of_the_subject
    assert len(day.meetings) == 2
    assert set(day.due) == {"Send Dana Kim the renewal terms. (overdue)", "Send Sam the API keys."}
    assert day.needs_you == (drafted("Email Sam Lee: Keys"), drafted("Email Dana Kim: Terms"))
    assert set(day.unread) == {"Keel kickoff", "Globex kickoff"}


def test_what_atlas_prepared_for_a_meeting_is_in_its_ground_as_prepared(
    database: sqlite3.Connection,
) -> None:
    """Live 2026-11-18 nine chips drafted an email that already waited on Needs you, and one
    proposed the brief Atlas had already written for the meeting."""
    seed_a_day_with_dana_and_sam(database)
    meeting_id = a_meeting(database, "Keel pricing", NOW + timedelta(hours=1), DANA_HANDLE)
    a_brief(database, "pre", meeting_id, "Pre-meeting brief: Keel pricing", "Dana signs.")

    found = ground(database, PageSubject(kind="meeting", id=meeting_id))

    assert isinstance(found.subject, MeetingGround)
    assert found.subject.prepared == (
        "Pre-meeting brief, already written: Keel pricing",
        f"Draft waiting on Needs you: {drafted('Email Dana Kim: Terms')}",
    )
    assert found.day.needs_you == ()
    # The meeting itself is the page's subject, not the day's.
    assert found.day.meetings == ("Wednesday 18 November, 2:00 pm Keel renewal, with Dana Kim",)


def test_what_waits_on_needs_you_is_said_as_what_it_is_a_draft_only_when_it_is_one(
    database: sqlite3.Connection,
) -> None:
    seed_dana()
    a_draft(database, DANA_HANDLE, "Email Dana Kim: Terms")
    waiting: tuple[tuple[CardKind, str], ...] = (
        ("crm.change", "Move Dana Kim's renewal to Negotiating"),
        ("credits.spend", "Find Dana Kim's direct line"),
    )
    for kind, summary in waiting:
        approvals.create_card(
            database,
            session_id=work("job", summary, NOW).session_id,
            tool_call_id=summary,
            connection_id=None,
            account="me@esoteria.ai",
            kind=kind,
            payload={},
            summary=summary,
            now=NOW.timestamp(),
        )

    found = ground(database, DANA_PAGE).subject

    assert isinstance(found, RolodexGround)
    assert sorted(found.prepared) == [
        "Action waiting for the user's approval on Needs you: Move Dana Kim's renewal to "
        "Negotiating",
        f"Draft waiting on Needs you: {drafted('Email Dana Kim: Terms')}",
        "Payment waiting for the user's approval on Needs you: Find Dana Kim's direct line",
    ]


def test_a_document_page_holds_the_document_itself_as_prepared(
    database: sqlite3.Connection,
) -> None:
    """Live 2026-11-18 the Weekly pipeline check offered "Prepare the weekly pipeline brief"."""
    seed_a_day_with_dana_and_sam(database)
    morning = a_brief(database, "morning", None, "Dana is waiting", "Send Dana Kim the terms.")

    found = ground_of(
        database,
        SuggestedPage(
            kind="document",
            title="Dana is waiting",
            lines=["Send Dana Kim the terms."],
            subject=PageSubject(kind="document", id=morning),
        ),
        now=NOW,
    )

    assert isinstance(found.subject, DocumentGround)
    assert found.subject.kind == "morning brief"
    assert found.subject.prepared == (
        "This page itself, the morning brief: Dana is waiting",
        f"Draft waiting on Needs you: {drafted('Email Dana Kim: Terms')}",
    )
    # A brief with no meeting is about the people its lines name.
    assert [person.name for person in found.subject.people] == ["Dana Kim"]
    assert found.day.meetings == ("Wednesday 18 November, 2:00 pm Keel renewal, with Dana Kim",)


def test_a_meeting_says_whether_it_is_to_come_under_way_or_over_and_the_key_moves(
    database: sqlite3.Connection,
) -> None:
    """Live 2026-11-18 a workshop under way since 7:15 pm was offered its brief."""
    seed_dana()
    meeting_id = a_meeting(
        database,
        "Keel workshop",
        NOW + timedelta(hours=1),
        DANA_HANDLE,
        minutes=60,
        agenda="Carve up the renewal.",
    )
    subject = PageSubject(kind="meeting", id=meeting_id)
    moments = (NOW, NOW + timedelta(hours=1, minutes=15), NOW + timedelta(hours=3))

    grounds = [ground(database, subject, now=moment) for moment in moments]

    states = [g.subject.state for g in grounds if isinstance(g.subject, MeetingGround)]
    assert states == ["to come", "under way", "over"]
    first = grounds[0].subject
    assert isinstance(first, MeetingGround)
    assert first.when == "Wednesday 18 November 2026, 11:00 am to 12:00 pm"
    assert first.agenda == "Carve up the renewal."
    assert len({str(keyed(g)) for g in grounds}) == 3


def test_a_meeting_s_ground_holds_the_open_items_naming_its_people(
    database: sqlite3.Connection,
) -> None:
    """Live 2026-11-18 "Kestrel Labs owes the signed pilot order form" never reached the pilot
    review's page."""
    seed_dana()
    seed_sam()
    item_due(database, "Dana Kim owes the signed order form.", NOW + timedelta(days=1))
    item_due(database, "Sam sends the keys.", NOW + timedelta(days=1), (SAM_HANDLE,))
    meeting_id = a_meeting(database, "Keel review", NOW + timedelta(hours=1), DANA_HANDLE)

    found = ground(database, PageSubject(kind="meeting", id=meeting_id)).subject

    assert isinstance(found, MeetingGround)
    assert found.open_items == (
        "Dana Kim owes the signed order form. Atlas's next step: Do it."
        " (due Thursday 19 November, 10:00 am)",
    )


def test_a_recorded_meeting_says_whether_its_reading_found_anything(
    database: sqlite3.Connection,
) -> None:
    seed_dana()
    meeting_id = a_meeting(database, "Stand-up", NOW - timedelta(days=1), DANA_HANDLE)
    written_up(database, meeting_id, "# Stand-up\nNothing else was discussed.", ())
    upcoming = a_meeting(database, "Keel review", NOW + timedelta(hours=1), DANA_HANDLE)

    held = ground(database, PageSubject(kind="meeting", id=meeting_id)).subject
    coming = ground(database, PageSubject(kind="meeting", id=upcoming)).subject

    assert isinstance(held, MeetingGround) and isinstance(coming, MeetingGround)
    assert (held.read, held.decisions, held.promises) == (True, (), ())
    assert not coming.read


def test_a_promise_says_whose_it_is_and_where_it_stands(database: sqlite3.Connection) -> None:
    seed_dana()
    meeting_id = a_meeting(database, "Keel check-in", NOW - timedelta(days=37), DANA_HANDLE)
    written_up(
        database,
        meeting_id,
        "## Outcome\nDana needs the quote.",
        (
            Promise(
                "user", "Dana", "Send the quote", "I'll send", None, "next week", "atlas", None
            ),
            Promise("user", "Dana", "Send the deck", "I'll send", None, "2026-10-20", "you", None),
            Promise("theirs", "Dana", "Intro to Lee", "I'll intro", None, "tomorrow", None, None),
            Promise("user", "Dana", "Catch up", "Let's", None, "2026-11-18", None, None),
            Promise("user", "Dana", "Send notes", "I'll", None, "2026-11-19", None, None),
        ),
    )
    said_on = "Monday 12 October 2026"

    found = ground(database, PageSubject(kind="meeting", id=meeting_id)).subject

    assert isinstance(found, MeetingGround)
    assert found.promises == (
        PromiseFact(
            "you, to Dana", "Send the quote", "next week", said_on, "overdue", said_days_ago=37
        ),
        PromiseFact("you, to Dana", "Send the deck", "2026-10-20", said_on, "overdue"),
        PromiseFact("Dana", "Intro to Lee", "tomorrow", said_on, "theirs"),
        PromiseFact("you, to Dana", "Catch up", "2026-11-18", said_on, "open", when_due="today"),
        PromiseFact(
            "you, to Dana", "Send notes", "2026-11-19", said_on, "open", when_due="tomorrow"
        ),
    )


def test_a_persons_promises_are_theirs_by_their_whole_name_or_a_first_name_alone(
    database: sqlite3.Connection,
) -> None:
    seed_dana()
    call = a_meeting(
        database, "Keel and Lumen", NOW - timedelta(days=2), DANA_HANDLE, "dana@lumen.io"
    )
    written_up(
        database,
        call,
        "## Outcome\nTwo Danas.",
        (
            Promise("user", "Dana Lee", "Send Lumen the deck", "I'll", None, None, None, None),
            Promise("user", "Dana Kim", "Send Keel the terms", "I'll", None, None, None, None),
            Promise("user", "Dana", "Book the review", "I'll", None, None, None, None),
        ),
    )

    found = ground(database, DANA_PAGE).subject

    assert isinstance(found, RolodexGround)
    assert [promise.task for promise in found.promises] == [
        "Send Keel the terms",
        "Book the review",
    ]


def test_a_company_s_ground_holds_its_deals_people_meetings_and_open_items(
    database: sqlite3.Connection,
) -> None:
    """Live 2026-11-18 Brightwell Foods went to the model as `Person: Brightwell Foods; client`:
    no deal, close date, people or meetings, and the Open item naming "Brightwell renewal"
    missed."""
    renewal = {
        "name": "Keel renewal",
        "stage": "negotiating",
        "amount": 84000,
        "currency": "USD",
        "close": "2026-12-15",
        "next_step": "Send revised terms",
        "people": ["people/dana-kim", "people/kai-tan", "people/ola-berg"],
    }
    seed_dana()
    page(
        "companies/keel-marine.md",
        "A client since 2024.",
        name="Keel Marine",
        domains=["keelmarine.com"],
        industry="Shipping",
        relationship="client",
        deals=[renewal],
    )
    page(
        "people/lee-park.md",
        name="Lee Park",
        handles=["lee@keelmarine.com"],
        company="companies/keel-marine",
        title="Controller",
    )
    page("people/kai-tan.md", name="Kai Tan")
    page("people/ola-berg.md", name="Ola Berg", company="companies/tern-shipping")
    seed_sam()
    a_meeting(database, "Keel kickoff", NOW - timedelta(days=7), "lee@keelmarine.com")
    a_meeting(database, "Keel ops", NOW + timedelta(days=2), "ops@keelmarine.com")
    item_due(database, "Send the revised Keel renewal terms.", NOW + timedelta(days=3))
    item_due(database, "Lee waits on the report.", NOW + timedelta(days=3), ("Lee Park",))
    item_due(database, "Sam sends the keys.", NOW + timedelta(days=3), (SAM_HANDLE,))

    found = ground(database, PageSubject(kind="rolodex", id="companies/keel-marine.md")).subject

    assert isinstance(found, CompanyGround)
    assert found.page.kind == "company"
    assert found.page.role == "Shipping"
    assert found.deals == (
        DealFact("Keel renewal", "negotiating", "84,000 USD", "2026-12-15", "Send revised terms"),
    )
    # Ola is on the deal but works at another company.
    assert [person.name for person in found.people] == ["Dana Kim", "Kai Tan", "Lee Park"]
    assert found.people[0].role == "Head of Operations, Keel Marine"
    assert {item.split(" Atlas's")[0] for item in found.open_items} == {
        "Send the revised Keel renewal terms.",
        "Lee waits on the report.",
    }
    assert found.last_meeting == "Wednesday 11 November, 10:00 am Keel kickoff, with Lee Park"
    assert found.next_meeting == "Friday 20 November, 10:00 am Keel ops, with ops@keelmarine.com"


def test_memory_goes_as_its_words_without_when_and_where_it_was_said(
    database: sqlite3.Connection,
) -> None:
    """Live 2026-11-18 every memory line ended "(you said on What Atlas knows, Nov 18, 2026)",
    and the founder's key line was cut short for it."""
    rep_word.add_line("about", "Name: Maya Okafor", at=NOW, kept_out=lambda _: None)
    rep_word.add_line("context", "The user is not in sales.", at=NOW, kept_out=lambda _: None)

    memory = ground(database, None).user.memory

    assert memory == ("Name: Maya Okafor", "The user is not in sales.")
