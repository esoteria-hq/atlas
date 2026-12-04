"""Mail that arrives while the computer sleeps, in a mailbox no change notice is set up for: the
wake reads it once from where the mailbox reader stopped, and the sleep's record counts that
reader. A mailbox the user no longer lets Atlas read stays unread."""

from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, datetime
from typing import Any
from urllib.parse import parse_qsl, urlsplit

import pytest
from fastapi.testclient import TestClient

from atlas import config
from atlas.integrations.google import GOOGLE_SCOPES
from atlas.store import source_positions
from atlas.store.db import connect
from tests.api.google_accounts import connect_google
from tests.api.model_calls import wait_calls
from tests.api.rpc import Json, Rpc
from tests.api.sleeping_computer import SleepingComputer
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.google_data import Mail
from tests.waits import quiet_for, until

USER = "user@acme.com"


@pytest.fixture
def computer() -> SleepingComputer:
    return SleepingComputer()


@pytest.fixture
def clock() -> MovableClock:
    return MovableClock(at(8, 30))


@pytest.fixture
def app_options(computer: SleepingComputer) -> dict[str, Any]:
    return {"run_briefs": False, "observe_sources": True, "sleep_gauge": computer}


@pytest.fixture
def database() -> Iterator[Any]:
    with closing(connect()) as database:
        yield database


def at(hour: int, minute: int = 0, day: int = 9) -> datetime:
    return datetime(2026, 10, day, hour, minute, tzinfo=UTC)


def sleep_record(rpc: Rpc) -> Json | None:
    page = rpc.call("trail.list", {"words": "slept"})
    found = [each for each in page["records"] if str(each["id"]).startswith("sleep:")]
    return found[0] if found else None


def caught_up(rpc: Rpc) -> Json | None:
    record = sleep_record(rpc)
    return record if record and str(record["text"]).startswith("Caught up") else None


def observed(database: Any, provider_id: str) -> int:
    return database.execute(
        "SELECT count(*) FROM proactive_observations WHERE source='mail.changed' AND resource=?",
        (provider_id,),
    ).fetchone()[0]


def connected_and_resting(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, fake_openai: FakeOpenAI, database: Any
) -> str:
    """Connect Google with no Gmail notice set up; the account, once its first review is done and
    its mailbox reader rests at a saved position."""
    fake_openai.reply("Connected account reviewed privately; no useful result.")
    account = connect_google(rpc, browser, fake_google, USER)
    wait_calls(rpc, fake_openai, 1)
    until(lambda: source_positions.find(database, account, "mail"))
    return account


def arrives_asleep(fake_google: FakeGoogle, computer: SleepingComputer, clock: MovableClock) -> str:
    """The computer sleeps 15 h and an email arrives meanwhile; its message id."""
    computer.sleep(at(8, 35), at(23, 35))
    mail = Mail(
        "asleep-thread",
        sender="Customer <buyer@customer.com>",
        subject="Signed order form",
        text="The signed order form is attached; please confirm the start date.",
        received=int(at(12).timestamp() * 1000),
    )
    fake_google.mailbox(USER).add(mail)
    return "asleep-thread-1"


def test_mail_arriving_asleep_without_a_notice_is_read_once_on_the_wake(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    computer: SleepingComputer,
    database: Any,
) -> None:
    config.save_rep_timezone("UTC")
    connected_and_resting(rpc, browser, fake_google, fake_openai, database)
    assert quiet_for(0.7, lambda: fake_google.history_reads(USER)), "nothing reads on a timer"
    message = arrives_asleep(fake_google, computer, clock)
    fake_openai.reply("Read the signed order form; nothing to tell the user yet.")

    clock.now = at(23, 35)

    wait_calls(rpc, fake_openai, 2)
    assert "please confirm the start date" in str(fake_openai.requests[-1]["input"])
    record = until(lambda: caught_up(rpc))
    assert record["text"].startswith("Caught up after") and record["text"].endswith("slept 15 h")
    assert "Connections read 1 of 1" in record["detail"]
    reads = len(fake_google.history_reads(USER))
    assert reads == 1, "one read from the saved position, not a fresh look back"
    assert quiet_for(0.7, lambda: len(fake_google.history_reads(USER)) > reads)
    assert observed(database, message) == 1
    assert len(fake_openai.requests) == 2


def test_a_mailbox_the_user_stopped_atlas_reading_stays_unread_on_the_wake(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    computer: SleepingComputer,
    database: Any,
) -> None:
    config.save_rep_timezone("UTC")
    connected_and_resting(rpc, browser, fake_google, fake_openai, database)
    without_gmail = [scope for scope in GOOGLE_SCOPES if "gmail" not in scope]
    fake_google.accept_code("code-again", USER, scopes=without_gmail)
    url: str = rpc.call("connection.start", {"provider": "google"})["url"]
    state = dict(parse_qsl(urlsplit(url).query))["state"]
    browser.get("/oauth/callback", params={"code": "code-again", "state": state})
    [connection] = rpc.call("connection.list")["connections"]
    assert "Gmail" not in connection["products"]
    gmail_before = len(fake_google.gmail_reads(USER))
    message = arrives_asleep(fake_google, computer, clock)

    clock.now = at(23, 35)

    record = until(lambda: caught_up(rpc))
    assert "No connection to read" in record["detail"]
    assert quiet_for(0.7, lambda: len(fake_google.gmail_reads(USER)) > gmail_before)
    assert observed(database, message) == 0


def test_a_mailbox_failing_on_the_wake_is_told_and_read_once_when_it_answers(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    computer: SleepingComputer,
    database: Any,
) -> None:
    config.save_rep_timezone("UTC")
    connected_and_resting(rpc, browser, fake_google, fake_openai, database)
    message = arrives_asleep(fake_google, computer, clock)
    fake_google.refuse_gmail(USER, 503)

    clock.now = at(23, 35)

    failing = until(
        lambda: (record := sleep_record(rpc)) and "couldn't read Google" in record["detail"]
    )
    assert failing
    assert observed(database, message) == 0
    fake_openai.reply("Read the signed order form; nothing to tell the user yet.")
    fake_google.heal_gmail(USER)

    wait_calls(rpc, fake_openai, 2)
    record = until(lambda: caught_up(rpc))
    assert "Connections read 1 of 1" in record["detail"]
    assert observed(database, message) == 1
