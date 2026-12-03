"""When the hour's and the day's readings are due: mail the look after the hour keeps is read that
hour; the day's reading reads Slack from the last day's reading, not from a later hourly one;
a CRM that needs reconnecting gets no day's reading; an account whose envelopes can't be read
holds up no hourly reading; and once the first fill can't pay for a reading, the hourly reading
reads the people it left."""

from contextlib import closing
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas import config
from atlas.integrations.google import GOOGLE_SCOPES
from atlas.store import rolodex_notes
from atlas.store.db import connect
from tests.api.google_accounts import connect_google, sign_in
from tests.api.loop_passes import envelope_passes
from tests.api.rolodex_readings import (
    DONE_WHAT,
    READ_PRIYA,
    connect_crm,
    ended,
    hosted,
    log_heading,
    looked,
    looked_at_least,
    mail_from_priya,
    quiet,
    readings,
    to_read,
    wait_until,
)
from tests.api.rpc import Rpc
from tests.api.slack_cards import ESOTERIA, ROWAN
from tests.api.slack_chat import connect_slack
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.fake_slack import FakeSlack
from tests.fakes.google_data import Mail

START = datetime(2026, 10, 9, 3, 0, tzinfo=UTC)


@pytest.fixture
def clock() -> MovableClock:
    return MovableClock(START)


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"run_briefs": False, "own_work": {"rolodex_readings", "rolodex_envelopes"}}


def at(hour: int, minute: int = 0, day: int = 9, second: int = 0) -> datetime:
    return datetime(2026, 10, day, hour, minute, second, tzinfo=UTC)


def rows(query: str) -> list[tuple[Any, ...]]:
    with closing(connect()) as database:
        return database.execute(query).fetchall()


def leave_a_note(when: datetime) -> None:
    with closing(connect()) as database:
        rolodex_notes.leave(
            database,
            about="people/sam-lee.md",
            kind="person",
            claim="Sam Lee moved from Acme to Ramp",
            words="Sam left Acme, he's at Ramp now",
            source="the user's chat",
            left_by="upkeep",
            now=when.timestamp(),
        )


def test_mail_the_look_after_the_hour_keeps_is_read_that_hour(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An email at 10:50, after the last look before the hour, is read at 11:00, not 12:00."""
    passes = envelope_passes(monkeypatch)
    config.save_rep_timezone("UTC")
    connect_google(rpc, browser, fake_google, "dana@example.com")
    wait_until(lambda: rpc.call("rolodex.pages")["first_fill"]["done"] is True)
    clock.now = at(10, 45)
    looked(passes, lambda: looked_at_least(at(10, 45)))
    mail_from_priya(fake_google, at(10, 50))
    fake_openai.reply(READ_PRIYA)
    fake_openai.reply("Read Priya.")

    clock.now = at(11, 0, second=5)

    wait_until(lambda: ended("nightly") == ["completed"])
    assert "This hour's reading, 2026-10-09 11:00" in readings(fake_openai)[-1]


def test_the_days_reading_reads_slack_from_the_last_days_reading_not_a_later_hourly_one(
    rpc: Rpc,
    browser: TestClient,
    fake_slack: FakeSlack,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    config.save_rep_timezone("UTC")
    connect_slack(rpc, browser, fake_slack, ESOTERIA, ROWAN)
    fake_openai.reply("Read today's Slack.")
    clock.now = at(21)
    wait_until(lambda: ended("nightly") == ["completed"])
    # A note left at 22:05 starts the 23:00 hourly reading, which reads no Slack.
    clock.now = at(22, 5)
    leave_a_note(at(22, 5))
    fake_openai.reply("Applied the note.")
    clock.now = at(23)
    wait_until(lambda: ended("nightly") == ["completed"] * 2)
    fake_openai.reply("Read the next day's Slack.")

    clock.now = at(21, day=10)

    wait_until(lambda: ended("nightly") == ["completed"] * 3)
    next_day = readings(fake_openai)[-1]
    assert "only what is new since the last day's reading (2026-10-09 21:00)" in next_day


def test_a_crm_that_needs_reconnecting_gets_no_days_reading(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    config.save_rep_timezone("UTC")
    fake_openai.reply("Read the CRM back.")
    connect_crm("dana@example.com")
    wait_until(lambda: ended("first_fill") == ["completed"])
    with closing(connect()) as database:
        database.execute("UPDATE connections SET state = 'needs_reconnect'")
        database.commit()

    for day in (9, 10):
        fake_openai.reply("Nothing I can read.")
        clock.now = at(21, day=day)
        quiet()
        quiet()

    assert ended("nightly") == []


def test_google_connected_for_drive_alone_owes_no_first_fill_and_holds_up_no_note(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    config.save_rep_timezone("UTC")
    fake_openai.reply(log_heading(DONE_WHAT))
    fake_openai.reply("Read the CRM back.")
    connect_crm("dana@example.com")
    wait_until(lambda: ended("first_fill") == ["completed"])
    scopes = [s for s in GOOGLE_SCOPES if "gmail" not in s and "calendar" not in s]
    fake_google.accept_code("code-drive", "dana@example.com", scopes=scopes)
    sign_in(rpc, browser, "code-drive")
    quiet()
    clock.now = at(10, 5)
    leave_a_note(at(10, 5))
    fake_openai.reply("Applied the note.")

    clock.now = at(11)

    wait_until(lambda: ended("nightly") == ["completed"])
    assert rpc.call("rolodex.pages")["first_fill"]["done"] is True


def test_gmail_refusing_every_read_holds_up_no_note(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    """A Workspace account with Gmail off answers 403 while it stays connected."""
    config.save_rep_timezone("UTC")
    fake_google.refuse_gmail("dana@example.com", 403)
    connect_google(rpc, browser, fake_google, "dana@example.com")
    wait_until(
        lambda: (
            rows("SELECT 1 FROM rolodex_envelope_reads WHERE part = 'mail' AND problem IS NOT NULL")
            != []
        )
    )
    clock.now = at(10, 5)
    leave_a_note(at(10, 5))
    fake_openai.reply("Applied the note.")

    clock.now = at(11)

    wait_until(lambda: ended("nightly") == ["completed"])


def test_once_the_first_fill_cant_pay_the_hourly_reading_reads_the_people_it_left(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    hosted()
    config.save_rep_timezone("UTC")
    fake_google.mailbox("dana@example.com").add(
        *(
            Mail(
                f"t-{n}",
                sender=f"Person {n} <person{n}@company{n}.com>",
                to="dana@example.com",
                subject=f"Hello {n}",
                received=int((START - timedelta(days=n + 1)).timestamp() * 1000),
            )
            for n in range(3)
        )
    )
    fake_openai.reply("Read nobody before the limit.")
    fake_openai.reply("Read the people left.")
    connect_google(rpc, browser, fake_google, "dana@example.com")
    wait_until(lambda: len(ended("first_fill")) == 1 and not any(g for *_, g in to_read()))

    # The first fill's whole limit is spent: this hour's reading carries it on.
    with closing(connect()) as database:
        database.execute(
            "UPDATE tasks SET spent_usd = ? WHERE id IN (SELECT task_id FROM rolodex_readings)",
            (config.rolodex_settings().first_fill_usd,),
        )
        database.commit()

    wait_until(lambda: ended("nightly") == ["completed"])
    hour = readings(fake_openai)[-1]
    assert "This hour's reading, 2026-10-09 03:00" in hour
    assert "### Person 0 <person0@company0.com>" in hour
    assert len(ended("first_fill")) == 1
