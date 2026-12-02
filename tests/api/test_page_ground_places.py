"""Where the ground says a waiting card is: on Needs you only when Needs you shows it
(`card_scope`), a chat's card in that chat by the chat's title, and a card hidden from Needs you by
review visibility nowhere. The verdict on `db1c5203` (finding 3): a draft Atlas wrote in a chat
read "Already prepared, waiting on them in Needs you", a starter rested on it as "Drafted and
waiting in Needs you", and the empty Needs you offered that starter."""

import sqlite3
from collections.abc import Iterator
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from atlas.api.contracts.page_suggestions import PageSubject
from atlas.api.day_starters import material
from atlas.api.page_grounds import ground_of
from atlas.api.page_suggestions import INSTRUCTIONS as CHIPS
from atlas.page_ground import MeetingGround, PageGround, RolodexGround, keyed, render
from atlas.store import approvals, requested_actions, tasks, write_ups
from atlas.store.connections import save_connection
from atlas.store.db import connect
from atlas.store.write_ups import Promise
from tests.api.document_records import work
from tests.api.page_ground_seeds import (
    DANA_HANDLE,
    NOW,
    a_draft,
    a_meeting,
    a_page,
    drafted,
    seed_dana,
    written_up,
)

DANA_PAGE = PageSubject(kind="rolodex", id="people/dana-kim.md")
CHAT = "Introduce Luis Moreno to Dana"
INTRO = "Email Dana Kim: Luis Moreno"
TERMS = "Email Dana Kim: Terms"
IN_CHAT = f"Draft waiting in the chat “{CHAT}”: {drafted(INTRO)}"


@pytest.fixture
def database(isolated_home: Path) -> Iterator[sqlite3.Connection]:
    with closing(connect()) as opened:
        save_connection(
            opened, provider="google", address="me@esoteria.ai", name="Me", scopes=(), now=1.0
        )
        yield opened


def ground(
    database: sqlite3.Connection, subject: PageSubject | None, now: datetime = NOW
) -> PageGround:
    return ground_of(database, a_page(subject, "A page"), now=now)


def a_terms_call(database: sqlite3.Connection) -> str:
    held = a_meeting(database, "Terms call", NOW - timedelta(hours=2), DANA_HANDLE)
    promise = Promise("user", "Dana", "Send the terms", "I'll", None, None, None, None)
    written_up(database, held, "## Outcome\nTerms.", (promise,))
    return held


def test_a_chats_waiting_draft_is_said_waiting_in_that_chat_by_its_title(
    database: sqlite3.Connection,
) -> None:
    seed_dana()
    held = a_terms_call(database)
    a_draft(database, DANA_HANDLE, INTRO, chat=CHAT)

    person = ground(database, DANA_PAGE)
    meeting = ground(database, PageSubject(kind="meeting", id=held))
    day = ground(database, None).day
    starters = material(database, NOW)

    assert isinstance(person.subject, RolodexGround)
    assert isinstance(meeting.subject, MeetingGround)
    assert person.subject.prepared == (IN_CHAT,)
    assert meeting.subject.prepared[-1] == IN_CHAT
    assert (
        f"Promise: you, to Dana: Send the terms; open; a draft to them waits in the chat “{CHAT}”:"
        f" {drafted(INTRO)}"
    ) in render(meeting)
    assert day.needs_you == ()
    assert day.in_chats == (IN_CHAT,)
    assert f"Already prepared: {IN_CHAT}" in starters
    for text in (render(person), render(meeting), starters):
        assert "Needs you" not in text
    assert "a draft waiting on Needs you or in a chat" in " ".join(CHIPS.split())


def test_a_draft_on_needs_you_is_said_there_beside_a_chats(database: sqlite3.Connection) -> None:
    seed_dana()
    a_draft(database, DANA_HANDLE, INTRO, chat=CHAT)
    a_draft(database, DANA_HANDLE, TERMS)

    person = ground(database, DANA_PAGE).subject
    day = ground(database, None).day
    starters = material(database, NOW)

    assert isinstance(person, RolodexGround)
    assert sorted(person.prepared) == sorted(
        (f"Draft waiting on Needs you: {drafted(TERMS)}", IN_CHAT)
    )
    assert day.needs_you == (drafted(TERMS),)
    assert day.in_chats == (IN_CHAT,)
    assert f"Already prepared, waiting on them in Needs you: {drafted(TERMS)}" in starters
    assert f"Already prepared, waiting on them in Needs you: {drafted(INTRO)}" not in starters


def test_a_card_hidden_from_needs_you_is_not_said(database: sqlite3.Connection) -> None:
    """A card waiting inside an Auto Review card is hidden from Needs you (`review_visibility`),
    so no suggestion may rest on it."""
    seed_dana()
    card = a_draft(database, DANA_HANDLE, INTRO)
    task = tasks.current(database, card.session_id)
    assert task is not None
    requested_actions.record(database, card.id, task.id, None)

    person = ground(database, DANA_PAGE).subject
    day = ground(database, None).day

    assert isinstance(person, RolodexGround)
    assert person.prepared == ()
    assert (day.needs_you, day.in_chats, day.set_aside) == ((), (), ())
    assert INTRO not in material(database, NOW)


def test_a_chats_draft_decided_moves_the_kept_answers_key(database: sqlite3.Connection) -> None:
    seed_dana()
    card = a_draft(database, DANA_HANDLE, INTRO, chat=CHAT)
    before = keyed(ground(database, DANA_PAGE))

    approvals.dismiss(database, card.id, now=NOW.timestamp())

    assert keyed(ground(database, DANA_PAGE)) != before


def test_a_promise_atlas_took_up_in_a_chat_is_said_waiting_in_that_chat(
    database: sqlite3.Connection,
) -> None:
    """A promise the user asked Atlas to do from the meeting's page runs in a chat of its own
    (`write_up_handlers.tell`), so what Atlas made for it waits there, never on Needs you."""
    seed_dana()
    held = a_meeting(database, "Terms call", NOW - timedelta(hours=2), DANA_HANDLE)
    promise = Promise("user", "Dana", "Send the terms", "I'll", None, None, None, None)
    write_up = written_up(database, held, "## Outcome\nTerms.", (promise,))
    asked = work("chat", "Send Dana the terms", NOW)
    write_ups.file_promise(database, write_up, 0, asked.id)
    database.execute("UPDATE tasks SET status = 'completed' WHERE id = ?", (asked.id,))
    approvals.create_card(
        database,
        session_id=asked.session_id,
        tool_call_id="terms-1",
        connection_id=None,
        account="me@esoteria.ai",
        kind="email.send",
        payload={"to": [DANA_HANDLE], "subject": "Terms", "body": "Here."},
        summary=TERMS,
        now=NOW.timestamp(),
    )

    meeting = ground(database, PageSubject(kind="meeting", id=held))

    assert isinstance(meeting.subject, MeetingGround)
    assert [p.state for p in meeting.subject.promises] == ["waiting in its chat"]
    text = render(meeting)
    assert (
        "Promise: you, to Dana: Send the terms; Atlas took it up in the chat “Send Dana the"
        " terms”, where it waits on the user"
    ) in text
    assert "Needs you" not in text
