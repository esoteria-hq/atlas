"""The Rolodex's hourly reading (.scratch/atlas-memory/spec.md, The Rolodex): the first reading at
or after the reading time is the day's, which reads Slack even when nothing else is new; and a
reading that failed, the day's or an hour's, ticks no one off and is read again the next hour."""

from contextlib import closing
from datetime import UTC, datetime

import yaml
from fastapi.testclient import TestClient

from atlas import config, paths
from atlas.store.connections import list_connections, mark_needs_reconnect
from atlas.store.db import connect
from atlas.store.rolodex_pages import Change, write
from tests.api.rolodex_hourly_cases import WRITE_PRIYA, at, leave_a_note, mail_from_tom, mail_read
from tests.api.rolodex_hourly_cases import app_options as app_options
from tests.api.rolodex_hourly_cases import clock as clock
from tests.api.rolodex_readings import (
    PRIYA_PAGE,
    READ_PRIYA,
    ended,
    mail_from_priya,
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
from tests.waits import quiet_for


def test_slack_is_read_by_the_days_reading_only_from_the_last_days_reading_on(
    rpc: Rpc,
    browser: TestClient,
    fake_slack: FakeSlack,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    config.save_rep_timezone("UTC")
    connect_slack(rpc, browser, fake_slack, ESOTERIA, ROWAN)
    clock.now = at(10, 5)
    leave_a_note(at(10, 5))
    fake_openai.reply("Applied the note.")
    clock.now = at(11)
    wait_until(lambda: ended("nightly") == ["completed"])

    fake_openai.reply("Read today's Slack.")
    clock.now = at(21)
    wait_until(lambda: ended("nightly") == ["completed"] * 2)
    fake_openai.reply("Read the next day's Slack.")
    clock.now = at(21, day=10)
    wait_until(lambda: ended("nightly") == ["completed"] * 3)

    hour, day, next_day = readings(fake_openai)
    assert "Slack (" not in hour and "Slack and the lint wait for the day's reading" in hour
    assert "The day's reading, 2026-10-09 21:00" in day and "lint after it" in day
    assert "Slack (" in day and "never before 2026-10-09" in day
    assert "only what is new since the last day's reading (2026-10-09 21:00)" in next_day


def test_an_hours_reading_after_the_days_leaves_slack_read_from_the_days(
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
    leave_a_note(at(21, 30))
    fake_openai.reply("Applied the note.")
    clock.now = at(22)
    wait_until(lambda: ended("nightly") == ["completed"] * 2)

    fake_openai.reply("Read the next day's Slack.")
    clock.now = at(21, day=10)

    wait_until(lambda: ended("nightly") == ["completed"] * 3)
    _, hour, next_day = readings(fake_openai)
    assert "This hour's reading, 2026-10-09 22:00" in hour and "Slack (" not in hour
    assert "only what is new since the last day's reading (2026-10-09 21:00)" in next_day


def test_a_reading_time_the_clocks_skip_is_the_days_once_an_hour_on(
    rpc: Rpc,
    browser: TestClient,
    fake_slack: FakeSlack,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    # 14 March 2027 in New York: 02:00 becomes 03:00, so 02:30 comes as 03:30 (07:30 UTC).
    paths.config_file().write_text(yaml.safe_dump({"rolodex": {"reading_time": "02:30"}}))
    config.save_rep_timezone("America/New_York")
    clock.now = datetime(2027, 3, 14, 5, 0, tzinfo=UTC)
    connect_slack(rpc, browser, fake_slack, ESOTERIA, ROWAN)

    clock.now = datetime(2027, 3, 14, 7, 5, tzinfo=UTC)
    assert quiet_for(0.7, lambda: readings(fake_openai))
    fake_openai.reply("Read today's Slack.")
    clock.now = datetime(2027, 3, 14, 8, 0, tzinfo=UTC)
    wait_until(lambda: ended("nightly") == ["completed"])
    clock.now = datetime(2027, 3, 14, 9, 0, tzinfo=UTC)

    assert quiet_for(0.7, lambda: len(readings(fake_openai)) > 1)
    assert "The day's reading, 2027-03-14 04:00" in readings(fake_openai)[0]


def test_a_slack_that_needs_reconnecting_starts_no_days_reading(
    rpc: Rpc,
    browser: TestClient,
    fake_slack: FakeSlack,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    config.save_rep_timezone("UTC")
    connect_slack(rpc, browser, fake_slack, ESOTERIA, ROWAN)
    with closing(connect()) as database:
        (slack,) = list_connections(database)
        mark_needs_reconnect(database, slack, "Slack signed Atlas out.")

    clock.now = at(21)

    assert quiet_for(0.7, lambda: readings(fake_openai))


def test_a_reading_that_failed_ticks_no_one_off_and_the_next_hour_reads_them(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    mail_read(rpc, browser, fake_google)
    write([Change("people/priya-shah.md", PRIYA_PAGE)], by="atlas", why="an earlier reading")
    mail_from_priya(fake_google, at(10, 15))
    clock.now = at(10, 16)
    wait_until(lambda: to_read() == [("priya@northwind.com", None, 0, 0)])
    fake_openai.fail(400, "invalid_request_error")
    clock.now = at(11)
    wait_until(lambda: ended("nightly") == ["failed"])
    wait_until(lambda: not to_read()[0][3])

    # Her page was there before and the reading never got to her mail: no try counted either.
    assert to_read() == [("priya@northwind.com", None, 0, 0)]

    fake_openai.reply(READ_PRIYA)
    fake_openai.reply("Read Priya's new mail; her page stands.")
    clock.now = at(12)
    wait_until(lambda: ended("nightly") == ["failed", "completed"])
    assert "### Priya Shah <priya@northwind.com>" in readings(fake_openai)[-1]
    wait_until(lambda: to_read() == [("priya@northwind.com", "kept", 0, 0)])


def test_a_reading_that_failed_keeps_whoever_it_had_given_a_page(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    mail_read(rpc, browser, fake_google)
    mail_from_priya(fake_google, at(10, 15))
    mail_from_tom(fake_google, at(10, 10))
    clock.now = at(10, 16)
    wait_until(lambda: len(to_read()) == 2)
    fake_openai.reply(READ_PRIYA)
    fake_openai.reply(WRITE_PRIYA)
    fake_openai.fail(400, "invalid_request_error")
    clock.now = at(11)
    wait_until(lambda: ended("nightly") == ["failed"])
    wait_until(lambda: not any(given for *_, given in to_read()))

    assert sorted(to_read()) == [
        ("priya@northwind.com", "kept", 0, 0),
        ("tom@acme.com", None, 0, 0),
    ]


def test_a_days_reading_that_failed_is_the_days_again_the_next_hour(
    rpc: Rpc,
    browser: TestClient,
    fake_slack: FakeSlack,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    config.save_rep_timezone("UTC")
    connect_slack(rpc, browser, fake_slack, ESOTERIA, ROWAN)
    fake_openai.fail(400, "invalid_request_error")
    clock.now = at(21)
    wait_until(lambda: ended("nightly") == ["failed"])

    fake_openai.reply("Read today's Slack.")
    clock.now = at(22)

    wait_until(lambda: ended("nightly") == ["failed", "completed"])
    assert "The day's reading, 2026-10-09 22:00" in readings(fake_openai)[-1]
    fake_openai.reply("Read the next day's Slack.")
    clock.now = at(21, day=10)
    wait_until(lambda: ended("nightly") == ["failed", "completed", "completed"])
    next_day = readings(fake_openai)[-1]
    assert "only what is new since the last day's reading (2026-10-09 22:00)" in next_day
