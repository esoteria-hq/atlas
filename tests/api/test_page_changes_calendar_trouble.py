"""pages.changed for a calendar in trouble: one that can't be read names the calendar, and again
when it can; one slow to answer holds back no other page; one that answers too late is named
once it answers in time; and a read losing its connection refreshes the words of the failed
cards waiting on it."""

from contextlib import closing

import pytest
from fastapi.testclient import TestClient

from atlas.api import page_changes
from atlas.store.db import connect
from tests.api.document_records import routine
from tests.api.google_accounts import connect_google
from tests.api.page_change_cases import (
    ADDRESS,
    Hanging,
    heard_since,
    meeting,
    named_since,
    offline_calendar,
    settled,
    with_calendar,
)
from tests.api.page_change_cases import app_options as app_options
from tests.api.page_change_cases import looks_often as looks_often
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.waits import until


def test_a_calendar_that_cant_be_read_names_the_calendar_and_again_when_it_can(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    clock: MovableClock,
    looks_often: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_google.calendar(ADDRESS).add(meeting(clock, "Buyer call"))
    with_calendar(rpc, browser, fake_google)

    with monkeypatch.context() as down:
        down.setattr(fake_google, "handle_async_request", offline_calendar(fake_google))
        # Calendar says it couldn't read the calendar, so an open page reads it again.
        assert until(named_since(rpc, "calendar"))
        settled(rpc)

    # Back with the same meetings: the page's problem line goes.
    assert until(named_since(rpc, "calendar"))


def test_a_calendar_slow_to_answer_holds_back_no_other_page(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    clock: MovableClock,
    looks_often: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with_calendar(rpc, browser, fake_google)
    hanging = Hanging(fake_google)
    monkeypatch.setattr(fake_google, "handle_async_request", hanging.handle_async_request)
    until(lambda: hanging.asked)

    routine("Partner portal", clock.now)

    assert until(named_since(rpc, "routines"))
    hanging.answers.set()


def test_a_calendar_that_answers_too_late_is_named_once_it_answers_in_time(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    clock: MovableClock,
    looks_often: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(page_changes, "PROVIDER_WITHIN", 0.5)
    fake_google.calendar(ADDRESS).add(meeting(clock, "Buyer call"))
    with_calendar(rpc, browser, fake_google)
    hanging = Hanging(fake_google)
    monkeypatch.setattr(fake_google, "handle_async_request", hanging.handle_async_request)

    # A look gives up on Google and the next asks again: a calendar read nobody knows the end of.
    assert until(lambda: hanging.asked >= 2)
    assert not named_since(rpc, "calendar")()
    hanging.answers.set()

    # The same meetings, but a desktop may have read the calendar failing meanwhile.
    assert until(named_since(rpc, "calendar"))


def test_a_read_losing_connection_refreshes_existing_failed_card_words(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
) -> None:
    from tests.api.test_failed_card_words import fail
    from tests.api.test_row_titles import draft

    until(heard_since(rpc, "pages.changed"))
    account = connect_google(rpc, browser, fake_google, "user@example.com")
    until(heard_since(rpc, "connections.changed"))
    with closing(connect()) as database:
        card = draft(
            database,
            "Email to priya@acme.com: Pilot",
            kind="email.send",
            payload={"to": ["priya@acme.com"], "subject": "Pilot", "body": "Hello"},
        )
        database.execute("UPDATE approvals SET connection_id=? WHERE id=?", (account, card.id))
        fail(database, card)
    for decision in ("not_now", "back_now"):
        rpc.call(
            "approval.decide",
            {
                "approval_id": card.id,
                "decision": decision,
                "by": "pressed",
            },
        )
    rpc.received()
    fake_google.revoke_sign_in("user@example.com")

    read = rpc.call(
        "calendar.list",
        {
            "connection_id": account,
            "start": "2026-11-14T00:00:00Z",
            "end": "2026-11-15T00:00:00Z",
        },
    )
    assert read["calendar_problem"]

    def updated(expected: str) -> bool:
        named = any(
            event["type"] == "pages.changed" and "approvals" in event["payload"]["pages"]
            for event in rpc.received()
        )
        if not named:
            return False
        shown = next(item for item in rpc.call("approval.list")["cards"] if item["id"] == card.id)
        return shown["stopped_on"] == expected

    assert until(lambda: updated("Atlas can't email priya@acme.com until Google is back."))
    stored = next(item for item in rpc.call("approval.list")["cards"] if item["id"] == card.id)
    assert stored["stopped_on"] == "Atlas can't email priya@acme.com until Google is back."
    connect_google(rpc, browser, fake_google, "user@example.com")
    assert until(lambda: updated("This email didn't go, and nothing was sent."))
