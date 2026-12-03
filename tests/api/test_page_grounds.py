"""The ground of a page's suggestions, read from a seeded store: the user, their day, and the
page's subject by kind (a meeting, a Rolodex page, a document, or a list's named people), looked
up by its id, never read from the page's lines."""

import sqlite3
from collections.abc import Iterator
from contextlib import closing
from datetime import timedelta
from pathlib import Path

import pytest

from atlas.api.contracts.page_suggestions import PageSubject
from atlas.api.page_grounds import ground_of
from atlas.page_ground import (
    CompanyGround,
    DocumentGround,
    MeetingGround,
    NoSubject,
    PersonFacts,
    PromiseFact,
    RolodexGround,
)
from atlas.store import open_items, sign_in_name
from atlas.store.connections import save_connection
from atlas.store.db import connect
from atlas.store.rolodex_overview import fingerprint
from atlas.store.rolodex_page_checks import words_of
from atlas.store.rolodex_pages import read
from tests.api.document_records import work
from tests.api.memory_calls import write_entries
from tests.api.page_ground_seeds import (
    NOW,
    a_draft,
    a_meeting,
    a_page,
    drafted,
    item_due,
    seed_dana,
    written_up,
)
from tests.api.rolodex_page_seeds import page

DANA = PersonFacts(
    name="Dana Kim",
    kind="person",
    role="Head of Operations, Keel Marine",
    relationship="client",
    last_touch="2026-11-10",
    waiting_on_user=True,
    owes=("you owe: send the renewal terms (due 2026-11-20)",),
)
SAID_ON = "Wednesday 18 November 2026"
PROMISES = (
    PromiseFact("you, to Dana", "Send the terms", "2026-11-20", SAID_ON, "open"),
    PromiseFact("Dana", "Take it to the board", None, SAID_ON, "theirs"),
)


@pytest.fixture
def database(isolated_home: Path) -> Iterator[sqlite3.Connection]:
    with closing(connect()) as opened:
        save_connection(
            opened, provider="google", address="me@example.com", name="Me", scopes=(), now=1.0
        )
        yield opened


def test_the_user_part_holds_their_name_addresses_memory_apps_and_latest_chats(
    database: sqlite3.Connection, isolated_home: Path
) -> None:
    sign_in_name.remember(database, "Rowan")
    write_entries(isolated_home, "USER.md", "Rowan is a founder and engineer, not in sales.")
    work("chat", "Ramp and the funds", NOW)

    user = ground_of(database, a_page(None, "x"), now=NOW).user

    assert user.name == "Rowan"
    assert user.addresses == ("me@example.com",)
    # Live 2026-11-18 the template's guidance, its empty fields and the block's header (with how
    # full it is) took the memory part's lines: only what Atlas knows of the user goes.
    assert user.memory == ("Rowan is a founder and engineer, not in sales.",)
    assert user.apps == ("Google",)
    # Atlas's own bundled skills say nothing of the user (live 2026-11-18 "about-atlas,
    # accessibility-pass, …"): only the user's own.
    assert user.skills == ()
    assert user.recent_chats == ("Ramp and the funds",)


def test_the_day_part_holds_meetings_still_to_come_items_due_and_what_waits(
    database: sqlite3.Connection,
) -> None:
    seed_dana()
    a_meeting(database, "Keel renewal", NOW + timedelta(hours=4), "dana@keelmarine.com")
    a_meeting(database, "Already held", NOW - timedelta(hours=1), "dana@keelmarine.com")
    a_meeting(database, "Tomorrow's call", NOW + timedelta(days=1), "dana@keelmarine.com")
    item_due(database, "Send Dana the renewal terms.", NOW - timedelta(hours=2))

    day = ground_of(database, a_page(None, "x"), now=NOW).day

    assert day.today == "Wednesday 18 November 2026"
    assert day.meetings == ("Wednesday 18 November, 2:00 pm Keel renewal, with Dana Kim",)
    assert day.due == ("Send Dana the renewal terms. (overdue)",)


def test_an_open_item_is_due_by_its_deadline_never_by_atlas_s_next_check(
    database: sqlite3.Connection,
) -> None:
    open_items.add(
        database,
        {
            "goal_key": "watch-keel",
            "text": "Watch for Dana's reply on the renewal.",
            "done_when": "Dana replied.",
            "next": "Look again at noon.",
            "waiting_on": "them",
            "people": [],
            "check_at": (NOW + timedelta(hours=1)).timestamp(),
        },
        evidence="Asked for.",
        task_id="",
        now=(NOW - timedelta(days=1)).timestamp(),
    )

    assert ground_of(database, a_page(None, "x"), now=NOW).day.due == ()


def test_a_rolodex_page_s_ground_is_its_facts_open_items_naming_them_and_meetings_with_them(
    database: sqlite3.Connection,
) -> None:
    seed_dana()
    a_meeting(database, "Keel kickoff", NOW - timedelta(days=7), "dana@keelmarine.com")
    a_meeting(database, "Keel renewal", NOW + timedelta(days=2), "dana@keelmarine.com")
    a_meeting(database, "Someone else", NOW + timedelta(days=1), "sam@globex.com")
    item_due(database, "Get the renewal signed.", NOW + timedelta(days=9), ("dana@keelmarine.com",))
    item_due(database, "Nothing to do with her.", NOW + timedelta(days=9), ("sam@globex.com",))

    subject = ground_of(
        database,
        a_page(PageSubject(kind="rolodex", id="people/dana-kim.md"), "Dana Kim"),
        now=NOW,
    ).subject

    assert isinstance(subject, RolodexGround)
    assert subject.page == DANA
    assert subject.open_items == (
        "Get the renewal signed. Atlas's next step: Do it. (due Friday 27 November, 10:00 am)",
    )
    assert subject.last_meeting == "Wednesday 11 November, 10:00 am Keel kickoff, with Dana Kim"
    assert subject.next_meeting == "Friday 20 November, 10:00 am Keel renewal, with Dana Kim"


def test_a_meeting_s_ground_is_its_people_promises_write_up_and_next_meeting(
    database: sqlite3.Connection,
) -> None:
    seed_dana()
    meeting_id = a_meeting(
        database, "Keel renewal", NOW - timedelta(hours=2), "dana@keelmarine.com"
    )
    a_meeting(database, "Keel follow-up", NOW + timedelta(days=3), "dana@keelmarine.com")
    a_meeting(database, "Someone else", NOW + timedelta(days=1), "sam@globex.com")
    written_up(database, meeting_id, "## Outcome\nDana wants the terms in writing.")

    subject = ground_of(
        database,
        a_page(PageSubject(kind="meeting", id=meeting_id), "Keel renewal"),
        now=NOW,
    ).subject

    assert isinstance(subject, MeetingGround)
    assert subject.title == "Keel renewal"
    assert subject.people == (DANA,)
    assert subject.when == "Wednesday 18 November 2026, 8:00 am to 8:30 am"
    assert subject.state == "over"
    assert subject.promises == PROMISES
    assert subject.written.startswith("## Outcome\nDana wants the terms in writing.")
    assert subject.next_meeting == "Saturday 21 November, 10:00 am Keel follow-up, with Dana Kim"


def test_a_document_s_ground_is_its_kind_and_its_meeting_s_people(
    database: sqlite3.Connection,
) -> None:
    seed_dana()
    meeting_id = a_meeting(
        database, "Keel renewal", NOW - timedelta(hours=2), "dana@keelmarine.com"
    )
    document_id = written_up(database, meeting_id, "## Outcome\nTerms in writing.")

    subject = ground_of(
        database,
        a_page(PageSubject(kind="document", id=document_id), "Terms in writing."),
        now=NOW,
    ).subject

    assert subject == DocumentGround(
        kind="write-up",
        title="Keel renewal",
        meeting="Keel renewal (Wednesday 18 November, 8:00 am to 8:30 am; over)",
        people=(DANA,),
        prepared=("This page itself, the write-up: Keel renewal",),
    )


def test_a_page_s_overview_is_its_words_not_its_shape(database: sqlite3.Connection) -> None:
    """Live 2026-11-18 a page's overview went to the model as a Python dict."""
    sasha = {"name": "Sasha Mehta", "handles": ["sasha@example.com"], "colleague": True}
    page("people/sasha-mehta.md", "Runs the rollout.", **sasha)
    written = read("people/sasha-mehta.md")
    assert written is not None
    overview: dict[str, object] = {
        "who": "Sasha runs the Atlas rollout.",
        "standing": [{"move": "user", "text": "He waits on your breakage plan."}],
        "next": "Send Sasha the breakage plan.",
        "sections": {},
        "written": "2026-11-18",
        "of": fingerprint(words_of(written.text)),
    }
    page("people/sasha-mehta.md", "Runs the rollout.", **sasha, overview=overview)

    subject = ground_of(
        database,
        a_page(PageSubject(kind="rolodex", id="people/sasha-mehta.md"), "Sasha Mehta"),
        now=NOW,
    ).subject

    assert isinstance(subject, RolodexGround)
    # Someone the user works with is said to be, so nothing is pitched to them.
    assert subject.page.relationship == "colleague"
    assert subject.page.overview == (
        "Sasha runs the Atlas rollout. He waits on your breakage plan (your move)."
        " Next: Send Sasha the breakage plan."
    )


def test_a_list_page_names_the_rolodex_pages_whose_whole_names_its_lines_hold(
    database: sqlite3.Connection,
) -> None:
    seed_dana()
    page("people/dan-o.md", name="Dan Okafor", handles=["dan@o.com"])

    subject = ground_of(
        database,
        a_page(None, "Trail: emailed Dana Kim the deck", "Trail: Danaher's invoice"),
        now=NOW,
    ).subject

    assert subject == NoSubject(related=(DANA,))


def test_a_subject_the_store_does_not_hold_falls_back_to_the_people_named(
    database: sqlite3.Connection,
) -> None:
    seed_dana()

    subject = ground_of(
        database,
        a_page(PageSubject(kind="meeting", id="gone"), "With Dana Kim"),
        now=NOW,
    ).subject

    assert subject == NoSubject(related=(DANA,))


def test_what_waits_on_the_user_is_in_their_day(database: sqlite3.Connection) -> None:
    a_draft(database, "dana@keelmarine.com", "Email Dana Kim: Terms")

    day = ground_of(database, a_page(None, "x"), now=NOW).day

    assert day.needs_you == (drafted("Email Dana Kim: Terms"),)


def test_a_person_s_and_their_company_s_ground_carry_the_promises_from_their_calls(
    database: sqlite3.Connection,
) -> None:
    seed_dana()
    held = a_meeting(database, "Keel renewal", NOW - timedelta(hours=2), "dana@keelmarine.com")
    written_up(database, held, "## Outcome\nDana wants the terms in writing.")
    other = a_meeting(database, "Globex sync", NOW - timedelta(hours=1), "sam@globex.com")
    written_up(database, other, "## Outcome\nNothing for Dana.", ())

    def subject_of(path: str) -> RolodexGround | CompanyGround:
        found = ground_of(
            database, a_page(PageSubject(kind="rolodex", id=path), "A page"), now=NOW
        ).subject
        assert isinstance(found, RolodexGround | CompanyGround)
        return found

    assert subject_of("people/dana-kim.md").promises == PROMISES
    assert subject_of("companies/keel-marine.md").promises == PROMISES
