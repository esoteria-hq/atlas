"""Off the server there is no route broker, so Gmail and Outlook never tell Atlas of new mail: a
mailbox nothing tells Atlas about is read again every few minutes, so new mail still reaches the
Decision model. One the route broker set up to tell Atlas still waits for its notice."""

import sqlite3
from contextlib import closing
from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas.api import quiet_sources
from atlas.integrations import google_event_bindings
from atlas.store import connections, source_positions
from atlas.store.db import connect
from tests.api.google_accounts import connect_google
from tests.api.loop_passes import Passes
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.fake_route_broker import FakeRouteBroker
from tests.fakes.google_data import Mail
from tests.waits import until

MAILBOX = "user@acme.com"
EVERY = timedelta(seconds=quiet_sources.READ_UNTOLD_MAIL_EVERY)


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"observe_sources": True}


def _mail_read(account: str) -> source_positions.Position | None:
    with closing(connect()) as database:
        position = source_positions.find(database, account, "mail")
        return position if position and position.marker else None


def _observed(account: str, thread: str) -> bool:
    """Whether the first email of `thread` reached the Decision model's inbox."""
    with closing(connect()) as database:
        return bool(
            database.execute(
                "SELECT 1 FROM proactive_observations "
                "WHERE source='mail.changed' AND connection_id=? AND resource=?",
                (account, f"{thread}-1"),
            ).fetchone()
        )


def _email(google: FakeGoogle, clock: MovableClock, thread: str) -> None:
    google.mailbox(MAILBOX).add(
        Mail(
            thread,
            sender="buyer@acme.com",
            subject="Pricing",
            text="Can you send the order form today?",
            received=int(clock().timestamp() * 1000),
        )
    )


def _connected(rpc: Rpc, browser: TestClient, google: FakeGoogle, model: FakeOpenAI) -> str:
    model.reply("Connected source assessed privately.")
    account = connect_google(rpc, browser, google, MAILBOX)
    until(lambda: _mail_read(account))
    return account


def test_a_mailbox_nothing_tells_atlas_about_is_read_again_after_a_few_minutes(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    account = _connected(rpc, browser, fake_google, fake_openai)
    looks = Passes(monkeypatch, "atlas.api.source_observers.receive_promises")
    looks.wait()
    _email(fake_google, clock, "second-email")

    clock.now += EVERY - timedelta(seconds=5)
    looks.wait()
    assert not _observed(account, "second-email")

    clock.now += timedelta(seconds=5)
    until(lambda: _observed(account, "second-email"))

    _email(fake_google, clock, "third-email")
    clock.now += EVERY
    until(lambda: _observed(account, "third-email"))


@pytest.mark.parametrize(
    "app_options", [{"observe_sources": True, "route_broker": FakeRouteBroker(mailbox=MAILBOX)}]
)
def test_a_mailbox_the_route_broker_set_up_to_tell_atlas_waits_for_its_notice(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_google.answer(
        "POST",
        "gmail.googleapis.com",
        "/gmail/v1/users/me/watch",
        {"historyId": "4410923", "expiration": str(int((clock().timestamp() + 86400) * 1000))},
    )
    account = _connected(rpc, browser, fake_google, fake_openai)
    until(
        lambda: any(
            bound.product == "gmail"
            for _route, bound in google_event_bindings.for_connection(account)
        )
    )
    # Mail read before its push was set up is read once more, then rests until a notice.
    clock.now += EVERY
    until(lambda: (read := _mail_read(account)) and read.next_at == source_positions.UNTIL_WOKEN)
    looks = Passes(monkeypatch, "atlas.api.source_observers.receive_promises")
    looks.wait()
    read = len(fake_google.history_reads(MAILBOX))

    _email(fake_google, clock, "second-email")
    clock.now += EVERY * 2
    looks.wait()

    assert len(fake_google.history_reads(MAILBOX)) == read
    assert not _observed(account, "second-email")


def _outlook(database: sqlite3.Connection) -> connections.Connection:
    return connections.save_connection(
        database, provider="microsoft", address=MAILBOX, name="", scopes=(), now=0.0
    )


def test_outlook_mail_with_no_subscription_rests_a_few_minutes() -> None:
    with closing(connect()) as database:
        account = _outlook(database)

        assert quiet_sources.mail_rests_until(account, 1000.0) == (
            1000.0 + quiet_sources.READ_UNTOLD_MAIL_EVERY
        )
