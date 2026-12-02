"""Which meetings get a brief (.scratch/routines-rework/issues/11-notes-on-built-in-briefs.md): the
user's switch, set in chat, is checked in code before a pre-meeting brief starts, so a meeting the
switch leaves out starts no run at all."""

import time
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.api.google_accounts import connect_google
from tests.api.rpc import Rpc
from tests.api.test_brief_run_now import meeting
from tests.api.test_briefs import wait_documents
from tests.api.tool_runs import run_tool
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI

TOMORROW = datetime(2026, 10, 10, 15, 0, tzinfo=UTC)


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"run_briefs": True}


@pytest.fixture(autouse=True)
def connected(rpc: Rpc, browser: TestClient, fake_google: FakeGoogle) -> None:
    rpc.call("brief.configure", {"morning": False})
    connect_google(rpc, browser, fake_google, "rep@example.com")


def briefed(
    rpc: Rpc, fake_google: FakeGoogle, fake_openai: FakeOpenAI, clock: MovableClock, count: int
) -> list[str]:
    """Tomorrow on the calendar, a sync with a colleague and then a call with Acme: the
    pre-meeting briefs written for them once the hour before comes, by title."""
    events = fake_google.calendar("rep@example.com")
    events.add(meeting("Team sync", TOMORROW, "dana@example.com"))
    events.add(meeting("Acme call", TOMORROW + timedelta(minutes=30), "priya@acme.com"))
    for _ in range(count):
        fake_openai.reply("Preparation for the meeting.")
    clock.now = TOMORROW - timedelta(minutes=20)
    wait_documents(rpc, count)
    time.sleep(1.5)
    return sorted(d["title"] for d in rpc.call("document.list")["documents"])


def test_skip_internal_meetings_starts_no_pre_meeting_brief_for_a_meeting_of_colleagues(
    rpc: Rpc, fake_google: FakeGoogle, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    switched = run_tool(
        fake_openai,
        rpc,
        "UpdateBriefNotes",
        {"action": "set_meetings", "brief": "pre", "meetings": "external"},
    )
    assert switched.result["meetings"]["pre"] == "external"
    asked = len(fake_openai.requests)

    assert briefed(rpc, fake_google, fake_openai, clock, 1) == ["Acme call"]
    assert not any("Team sync" in str(request) for request in fake_openai.requests[asked:])


def test_without_the_switch_every_accepted_meeting_is_briefed(
    rpc: Rpc, fake_google: FakeGoogle, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    assert briefed(rpc, fake_google, fake_openai, clock, 2) == [
        "Acme call",
        "Team sync",
    ]
