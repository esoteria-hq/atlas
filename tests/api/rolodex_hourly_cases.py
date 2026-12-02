"""What the Rolodex's hourly reading tests share (tests/api/test_rolodex_hourly_*.py): the
user's clock and mail, notes left, and the reading's scripted writes."""

from contextlib import closing
from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas import config
from atlas.store import rolodex_notes
from atlas.store.db import connect
from tests.api.google_accounts import connect_google
from tests.api.rolodex_readings import (
    PRIYA_PAGE,
    wait_until,
)
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import ToolCall
from tests.fakes.google_data import Mail


@pytest.fixture
def clock() -> MovableClock:
    return MovableClock(datetime(2026, 10, 9, 3, 0, tzinfo=UTC))


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"run_briefs": False, "own_work": {"rolodex_readings", "rolodex_envelopes"}}


def at(hour: int, minute: int = 0, day: int = 9) -> datetime:
    return datetime(2026, 10, day, hour, minute, tzinfo=UTC)


def mail_read(rpc: Rpc, browser: TestClient, fake_google: FakeGoogle) -> None:
    """The user's Google, connected and read back with nothing in it."""
    config.save_rep_timezone("UTC")
    connect_google(rpc, browser, fake_google, "dana@example.com")
    wait_until(lambda: rpc.call("rolodex.pages")["first_fill"]["done"] is True)


def leave_a_note(when: datetime) -> rolodex_notes.Note:
    with closing(connect()) as database:
        return rolodex_notes.leave(
            database,
            about="people/sam-lee.md",
            kind="person",
            claim="Sam Lee moved from Acme to Ramp",
            words="Sam left Acme, he's at Ramp now",
            source="the user's chat",
            left_by="upkeep",
            now=when.timestamp(),
        )


WRITE_PRIYA = ToolCall(
    "UpdateRolodex",
    {
        "action": "write",
        "files": [{"path": "people/priya-shah.md", "text": PRIYA_PAGE}],
        "why": "reading",
    },
)


def mail_from_tom(fake_google: FakeGoogle, when: datetime) -> None:
    fake_google.mailbox("dana@example.com").add(
        Mail(
            "t-intro",
            sender="Tom Reed <tom@acme.com>",
            to="dana@example.com",
            subject="Intro",
            received=int(when.timestamp() * 1000),
        )
    )
