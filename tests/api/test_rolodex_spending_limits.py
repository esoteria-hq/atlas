"""What is left of a Rolodex reading's spending limit never costs people their tries: no reading
starts on a remainder that can't pay for one model call, a reading that ended before its first
call is no one's try, and once the first fill's own limit is spent that way the hourly reading
carries the fill on (docs/guides/api/rolodex.md)."""

from contextlib import closing
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
import yaml
from fastapi.testclient import TestClient

from atlas import config, paths
from atlas.harness.loop import RUN_ANSWER_TOKENS
from atlas.harness.openai_transport import least_reserved
from atlas.store.allowances import SPEND_CAP_REACHED
from atlas.store.db import connect
from atlas.store.rolodex_pages import read
from atlas.store.rolodex_readings import READING_SHARE
from tests.api.google_accounts import connect_google
from tests.api.rolodex_readings import (
    DANA,
    connect_crm,
    ended,
    hosted,
    mail_from_priya,
    quiet,
    readings,
    to_read,
    wait_until,
)
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI

START = datetime(2026, 10, 9, 3, 0, tzinfo=UTC)


@pytest.fixture
def clock() -> MovableClock:
    return MovableClock(START)


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"run_briefs": False, "own_work": {"rolodex_readings", "rolodex_envelopes"}}


def _first_fill_limit(dollars: float) -> None:
    paths.config_file().write_text(yaml.safe_dump({"rolodex": {"first_fill_usd": dollars}}))


def _stopped_at_the_limit_with(left: float) -> None:
    """Every reading so far stopped at its spending limit, `left` dollars of the first fill's
    unspent; no one it was given has used a try."""
    with closing(connect()) as database:
        database.execute(
            "UPDATE tasks SET spent_usd = ?, status = 'failed', result = ?"
            " WHERE id IN (SELECT task_id FROM rolodex_readings)",
            (100.0 - left, SPEND_CAP_REACHED),
        )
        database.execute("UPDATE rolodex_to_read SET tries = 0, tries_upto = 0")
        database.commit()


def test_a_first_fill_limit_too_small_for_one_call_costs_no_one_a_try(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    """Live 2026-11-16 (runs 2026-11-16-15-11-27-1328, 2026-11-16-15-15-25-7912): with a small
    `first_fill_usd` each first-fill reading ended at its limit before one model call, every person
    it was given lost a try, and after three the first fill read done with no page."""
    least = least_reserved(config.language_model().model, RUN_ANSWER_TOKENS)
    _first_fill_limit(least * 1.01 / READING_SHARE)
    config.save_rep_timezone("UTC")
    mail_from_priya(fake_google)
    fake_openai.reply("Read Priya.")

    connect_google(rpc, browser, fake_google, "dana@example.com")

    wait_until(lambda: ended("first_fill") == ["failed"])
    for hours in (1, 2, 3, 4):
        clock.now = START + timedelta(hours=hours, minutes=1)
        quiet()
    assert ended("first_fill") == ["failed"]
    # Every model call is an hour's reading's, which carries the fill on with her.
    assert all(each.startswith("This hour's reading") for each in readings(fake_openai))
    assert "### Priya Shah <priya@northwind.com>" in readings(fake_openai)[0]


def test_no_first_fill_reading_starts_on_the_cent_its_last_one_left(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    hosted()
    config.save_rep_timezone("UTC")
    mail_from_priya(fake_google)
    fake_openai.reply("Read nobody before the limit.")
    connect_google(rpc, browser, fake_google, "dana@example.com")
    fake_openai.reply("Read Priya.")
    wait_until(lambda: ended("first_fill") == ["completed"] and not any(g for *_, g in to_read()))
    _stopped_at_the_limit_with(0.0001)

    for hours in (1, 2, 3, 4):
        clock.now = START + timedelta(hours=hours, minutes=1)
        quiet()

    assert ended("first_fill") == ["failed"]
    # The hour's reading carries the fill on: Priya is read by it, not by another first fill.
    assert "### Priya Shah <priya@northwind.com>" in readings(fake_openai)[1]
    assert ended("nightly")[0] == "completed"


def test_the_hourly_reading_carries_the_fill_on_once_its_own_limit_is_spent(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    hosted()
    config.save_rep_timezone("UTC")
    fake_openai.reply("Read back a year before the limit.")
    connect_crm("dana@example.com")
    wait_until(lambda: ended("first_fill") == ["completed"])
    _stopped_at_the_limit_with(0.0001)
    fake_openai.reply("Carried the first fill on.")

    clock.now = START.replace(hour=21, minute=1)

    wait_until(lambda: ended("nightly") == ["completed"])
    [_, day] = readings(fake_openai)
    assert "The first fill's own spending limit is spent" in day
    assert f"`{DANA}`" in day
    assert ended("first_fill") == ["failed"]


def log_md() -> str:
    page = read("log.md")
    return page.text if page else ""


def test_a_reading_stops_at_its_spending_limit(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
) -> None:
    # The reading's share of it more than a call reserves with no input, less than the reading's
    # first request.
    least = least_reserved(config.language_model().model, RUN_ANSWER_TOKENS)
    limit = least * 1.01 / READING_SHARE
    paths.config_file().write_text(yaml.safe_dump({"rolodex": {"first_fill_usd": limit}}))

    connect_crm("dana@example.com")
    wait_until(lambda: ended("first_fill") == ["failed"])

    assert readings(fake_openai) == []
    assert read("people/priya-shah.md") is None
    wait_until(lambda: "first fill | stopped at its spending limit" in log_md())
    # Quiet: the user sees no chat, card or task of it.
    assert rpc.call("session.list")["sessions"] == []
    assert rpc.call("approval.list")["cards"] == []
    assert rpc.call("task.list")["tasks"] == []


def _caps() -> list[float | None]:
    with closing(connect()) as database:
        rows = database.execute(
            "SELECT t.spend_cap_usd FROM rolodex_readings r JOIN tasks t ON t.id = r.task_id"
            " ORDER BY r.started_at"
        ).fetchall()
    return [cap for (cap,) in rows]


def test_a_self_hosted_atlas_reads_on_whatever_its_readings_have_spent(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    """The user's own model pays for a self-hosted Atlas's readings, so none has a limit."""
    config.save_rep_timezone("UTC")
    fake_openai.reply("Read back a year.")
    connect_crm("dana@example.com")
    wait_until(lambda: ended("first_fill") == ["completed"])
    with closing(connect()) as database:
        database.execute(
            "UPDATE tasks SET spent_usd = 1000 WHERE id IN (SELECT task_id FROM rolodex_readings)"
        )
        database.commit()
    fake_openai.reply("Read the day.")

    clock.now = START.replace(hour=21, minute=1)

    wait_until(lambda: ended("nightly") == ["completed"])
    assert _caps() == [None, None]
    with closing(connect()) as database:
        capped = database.execute("SELECT count(*) FROM tasks WHERE spend_cap_usd IS NOT NULL")
        assert capped.fetchone() == (0,)


def test_a_hosted_atlas_caps_its_first_fill_at_its_share_of_the_limit(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    hosted()
    fake_openai.reply("Read back a year.")

    connect_crm("dana@example.com")

    wait_until(lambda: ended("first_fill") == ["completed"])
    assert _caps() == [pytest.approx(100.0 * READING_SHARE)]
