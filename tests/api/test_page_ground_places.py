"""Where the ground says a waiting card is."""

import sqlite3
from collections.abc import Iterator
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from atlas.api.contracts.page_suggestions import PageSubject
from atlas.api.day_starters import material
from atlas.api.page_grounds import ground_of
from atlas.page_ground import PageGround, RolodexGround, keyed
from atlas.store import approvals, requested_actions, tasks
from atlas.store.connections import save_connection
from atlas.store.db import connect
from atlas.store.write_ups import Promise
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
            opened, provider="google", address="me@example.com", name="Me", scopes=(), now=1.0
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


def test_a_card_hidden_from_needs_you_is_not_said(database: sqlite3.Connection) -> None:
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
