"""How far the Rolodex's first fill has got, as rolodex.pages tells the app: how far back it has
read, how many people are left, and a fill a lost sign-in stopped partway, by its app and, when
the user has two of it, its account."""

from contextlib import closing

import pytest

from atlas.integrations.google import GOOGLE_SCOPES
from atlas.store import rolodex_envelopes, rolodex_log, rolodex_readings, rolodex_to_read
from atlas.store.connections import mark_needs_reconnect, save_connection
from atlas.store.db import connect
from atlas.store.rolodex_pages import ensure_folder
from tests.api.rpc import Rpc


@pytest.fixture(autouse=True)
def rolodex() -> None:
    ensure_folder()


def _from(address: str, name: str, at: float) -> rolodex_envelopes.Item:
    return rolodex_envelopes.Item(
        "email",
        f"m-{address}",
        f"t-{address}",
        at,
        "Hello",
        address,
        False,
        ((address, name, "from"),),
    )


def test_the_first_fill_says_how_far_back_it_has_read_then_how_many_people_are_left(
    rpc: Rpc,
) -> None:
    """Once the mail is read back, how far back stays the window's start; the people on it are
    what moves (.scratch/verification-2026-11-03/issues/33-rolodex-progress-line.md)."""
    now = 1_793_000_000.0
    with closing(connect()) as database:
        mail = save_connection(
            database,
            provider="google",
            address="dana@northwind.io",
            name="Dana",
            scopes=tuple(GOOGLE_SCOPES),
            now=now,
        )
        rolodex_envelopes.read_of(
            database, mail.id, "mail", connected_at=now, reads_back_to=now - 3 * 365 * 86400
        )
        rolodex_envelopes.read_back(
            database,
            mail.id,
            "mail",
            [_from("sam@acme.com", "Sam Lee", now - 86400)],
            cursor="next",
            reached=now - 30 * 86400,
            done=False,
            now=now,
        )
    reading_back = rpc.call("rolodex.pages")["first_fill"]
    with closing(connect()) as database:
        rolodex_envelopes.read_back(
            database,
            mail.id,
            "mail",
            [_from("raj@acme.com", "Raj Mehta", now - 400 * 86400)],
            cursor=None,
            reached=now - 3 * 365 * 86400,
            done=True,
            now=now,
        )
    read_back = rpc.call("rolodex.pages")["first_fill"]

    assert (reading_back["reached_back_to"], reading_back["people_left"]) == ("2026-09-26", None)
    assert (read_back["reached_back_to"], read_back["people_left"]) == (None, 2)
    assert read_back["done"] is False


def test_the_first_fill_goes_on_while_a_reading_holds_the_last_people(rpc: Rpc) -> None:
    """Seen in the real app 2026-11-16: with a mailbox just connected and its one batch of seven
    people being read, the Rolodex said the first fill was done and showed its empty page."""
    now = 1_793_000_000.0
    with closing(connect()) as database:
        mail = save_connection(
            database,
            provider="google",
            address="dana@northwind.io",
            name="Dana",
            scopes=tuple(GOOGLE_SCOPES),
            now=now,
        )
        rolodex_envelopes.read_of(
            database, mail.id, "mail", connected_at=now, reads_back_to=now - 3 * 365 * 86400
        )
        rolodex_envelopes.read_back(
            database,
            mail.id,
            "mail",
            [_from("sam@acme.com", "Sam Lee", now - 86400)],
            cursor=None,
            reached=now - 3 * 365 * 86400,
            done=True,
            now=now,
        )
        batch = rolodex_to_read.next_batch(database, people=10, threads=10)
        rolodex_to_read.give(database, "the-reading-at-work", batch, log_headings=0)
    rolodex_log.add("first fill", "imessage: back to 2026-10-01", at="2026-10-26 09:00")

    being_read = rpc.call("rolodex.pages")["first_fill"]

    assert [person.address for person in batch] == ["sam@acme.com"]
    assert being_read["begun"] is True
    assert being_read["done"] is False
    assert being_read["people_left"] == 1


def test_a_first_fill_cut_off_by_a_lost_sign_in_says_it_stopped_and_why_until_reconnected(
    rpc: Rpc,
) -> None:
    """Seen in the real app 2026-11-30: the Google sign-in was lost while two people on a mailbox
    just connected were still to read, and the Rolodex read the first fill as done and showed its
    empty welcome. It stopped partway, for Google, until Google is connected again."""
    now = 1_793_000_000.0
    with closing(connect()) as database:
        mail = save_connection(
            database,
            provider="google",
            address="dana@northwind.io",
            name="Dana",
            scopes=tuple(GOOGLE_SCOPES),
            now=now,
        )
        rolodex_envelopes.read_of(
            database, mail.id, "mail", connected_at=now, reads_back_to=now - 3 * 365 * 86400
        )
        rolodex_envelopes.read_back(
            database,
            mail.id,
            "mail",
            [_from("sam@acme.com", "Sam Lee", now - 86400), _from("raj@acme.com", "Raj", now)],
            cursor=None,
            reached=now - 3 * 365 * 86400,
            done=True,
            now=now,
        )
        mark_needs_reconnect(database, mail, "Sign in again.")
    rolodex_log.add("first fill", "imessage: back to 2026-10-01", at="2026-10-26 09:00")

    stopped = rpc.call("rolodex.pages")["first_fill"]
    with closing(connect()) as database:
        save_connection(
            database,
            provider="google",
            address="dana@northwind.io",
            name="Dana",
            scopes=tuple(GOOGLE_SCOPES),
            now=now + 60,
        )
    reconnected = rpc.call("rolodex.pages")["first_fill"]

    assert (stopped["done"], stopped["going_on"], stopped["stopped_by"]) == (
        False,
        False,
        {"connection_id": mail.id, "app": "Google", "account": None},
    )
    assert (reconnected["done"], reconnected["going_on"], reconnected["stopped_by"]) == (
        False,
        True,
        None,
    )


def test_a_first_fill_stopped_for_one_mailbox_goes_on_with_the_other_and_names_the_lost_one(
    rpc: Rpc,
) -> None:
    now = 1_793_000_000.0
    with closing(connect()) as database:
        lost, reading = (
            save_connection(
                database,
                provider="google",
                address=address,
                name="Dana",
                scopes=tuple(GOOGLE_SCOPES),
                now=now,
            )
            for address in ("dana@northwind.io", "dana@example.com")
        )
        for mail in (lost, reading):
            rolodex_envelopes.read_of(
                database, mail.id, "mail", connected_at=now, reads_back_to=now - 3 * 365 * 86400
            )
        rolodex_envelopes.read_back(
            database,
            reading.id,
            "mail",
            [_from("sam@acme.com", "Sam Lee", now - 86400)],
            cursor="next",
            reached=now - 30 * 86400,
            done=False,
            now=now,
        )
        mark_needs_reconnect(database, lost, "Sign in again.")
    rolodex_log.add("first fill", "imessage: back to 2026-10-01", at="2026-10-26 09:00")

    fill = rpc.call("rolodex.pages")["first_fill"]

    assert (fill["done"], fill["going_on"], fill["reached_back_to"]) == (False, True, "2026-09-26")
    assert fill["stopped_by"] == {
        "connection_id": lost.id,
        "app": "Google",
        "account": "dana@northwind.io",
    }


def test_a_sign_in_lost_after_the_first_fill_was_done_stopped_nothing(rpc: Rpc) -> None:
    now = 1_793_000_000.0
    with closing(connect()) as database:
        mail = save_connection(
            database,
            provider="google",
            address="dana@northwind.io",
            name="Dana",
            scopes=tuple(GOOGLE_SCOPES),
            now=now,
        )
        rolodex_readings.saw_fill(database, "google dana@northwind.io", now, 1)
        mark_needs_reconnect(database, mail, "Sign in again.")

    fill = rpc.call("rolodex.pages")["first_fill"]

    assert (fill["begun"], fill["done"], fill["going_on"], fill["stopped_by"]) == (
        True,
        True,
        False,
        None,
    )
