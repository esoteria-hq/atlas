"""Proof suite, briefs (.scratch/one-inbox/issues/04-proactivity-proof-suite.md): the morning brief
is written at its time on the user's clock into Documents, within its two-hour window; a window
Atlas waited for and missed is one stuck card; a pre-meeting brief comes an hour before an
accepted meeting and a day before a first meeting with someone outside."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from atlas import config
from tests.api.google_accounts import connect_google
from tests.api.model_calls import at_rest, wait_calls
from tests.api.proactive_cases_routines import (
    ME,
    param,
)
from tests.api.rpc import Json, Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.fake_typesafe import FakeTypeSafe
from tests.fakes.google_calendar import Event
from tests.waits import quiet_for, until


@pytest.fixture
def decision_model() -> FakeTypeSafe:
    return FakeTypeSafe()


@pytest.fixture
def app_options(decision_model: FakeTypeSafe) -> dict[str, Any]:
    return {"observe_sources": True, "decider": decision_model, "run_briefs": True}


# Briefs: when they are written and where they land.


@dataclass(frozen=True)
class Morning:
    id: str
    zone: str
    # The user's morning time; None keeps the default, 06:00.
    time: str | None
    # The clock's moves, each with how many briefs Documents holds once the engine has seen it.
    moves: tuple[tuple[datetime, int], ...]
    # The local date of each brief written, in Documents.
    written: tuple[str, ...]
    # Whether a stuck card says the window was missed.
    missed: bool = False
    off: bool = False
    xfail: str = ""


def _at(zone: str, day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 10, day, hour, minute, tzinfo=ZoneInfo(zone)).astimezone(UTC)


def _k(day: int, hour: int, minute: int = 0) -> datetime:
    return _at("Asia/Kolkata", day, hour, minute)


MORNINGS = [
    Morning("kolkata-a-minute-before-six", "Asia/Kolkata", None, ((_k(10, 5, 59), 0),), ()),
    Morning("kolkata-at-six", "Asia/Kolkata", None, ((_k(10, 6), 1),), ("2026-10-10",)),
    Morning(
        "kolkata-once-a-morning",
        "Asia/Kolkata",
        None,
        ((_k(10, 6), 1), (_k(10, 7), 1)),
        ("2026-10-10",),
    ),
    Morning(
        "kolkata-two-mornings",
        "Asia/Kolkata",
        None,
        ((_k(10, 6), 1), (_k(11, 6), 2)),
        ("2026-10-10", "2026-10-11"),
    ),
    Morning(
        "new-york-at-six",
        "America/New_York",
        None,
        ((_at("America/New_York", 10, 6), 1),),
        ("2026-10-10",),
    ),
    Morning(
        "new-york-at-five-fifty-nine",
        "America/New_York",
        None,
        ((_at("America/New_York", 10, 5, 59), 0),),
        (),
    ),
    Morning(
        "london-at-six", "Europe/London", None, ((_at("Europe/London", 10, 6), 1),), ("2026-10-10",)
    ),
    Morning(
        "london-after-fall-back",
        "Europe/London",
        None,
        ((_at("Europe/London", 25, 5, 59), 0), (_at("Europe/London", 25, 6), 1)),
        ("2026-10-25",),
    ),
    Morning(
        "sydney-at-six",
        "Australia/Sydney",
        None,
        ((_at("Australia/Sydney", 10, 6), 1),),
        ("2026-10-10",),
    ),
    Morning(
        "tokyo-seven-thirty",
        "Asia/Tokyo",
        "07:30",
        ((_at("Asia/Tokyo", 10, 7, 29), 0), (_at("Asia/Tokyo", 10, 7, 30), 1)),
        ("2026-10-10",),
    ),
    Morning(
        "los-angeles-late-at-23-59",
        "America/Los_Angeles",
        "23:59",
        ((_at("America/Los_Angeles", 9, 23, 58), 0), (_at("America/Los_Angeles", 9, 23, 59), 1)),
        ("2026-10-09",),
    ),
    Morning("kolkata-midnight", "Asia/Kolkata", "00:00", ((_k(10, 0), 1),), ("2026-10-10",)),
    Morning(
        "within-its-two-hour-window",
        "Asia/Kolkata",
        None,
        ((_k(10, 5, 59), 0), (_k(10, 7, 59), 1)),
        ("2026-10-10",),
    ),
    Morning(
        "a-window-it-waited-for-and-missed-is-a-stuck-card",
        "Asia/Kolkata",
        None,
        ((_k(10, 5, 59), 0), (_k(10, 8, 1), 0)),
        (),
        missed=True,
    ),
    Morning(
        "a-window-it-never-waited-for-leaves-nothing", "Asia/Kolkata", None, ((_k(10, 9), 0),), ()
    ),
    Morning(
        "switched-off-writes-nothing",
        "Asia/Kolkata",
        None,
        ((_k(10, 6), 0), (_k(11, 6), 0)),
        (),
        off=True,
    ),
]


@pytest.mark.parametrize("row", [param(row) for row in MORNINGS])
def test_the_morning_brief_is_written_at_its_time_into_documents(
    row: Morning, rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    config.save_rep_timezone(row.zone)
    settings: Json = {}
    if row.time:
        settings["morning_time"] = row.time
    if row.off:
        settings["morning"] = False
    if settings:
        rpc.call("brief.configure", settings)
    for _ in range(3):
        fake_openai.reply("# First move\nCall Acme about their decision.")
    for moment, count in row.moves:
        clock.now = moment
        if count:
            until(lambda count=count: len(rpc.call("document.list")["documents"]) >= count)
        else:
            assert quiet_for(0.5, lambda: rpc.call("document.list")["documents"])
        until(lambda: at_rest(rpc.call("task.list")["tasks"]))
    if row.missed:
        until(lambda: [c for c in rpc.call("execution.list")["cards"] if c.get("stuck_reason")])
    documents = rpc.call("document.list")["documents"]
    assert sorted(d["for_date"] for d in documents) == list(row.written), documents
    assert all(d["kind"] == "morning" for d in documents)
    stuck = [c for c in rpc.call("execution.list")["cards"] if c.get("stuck_reason")]
    assert bool(stuck) is row.missed, stuck
    if row.missed:
        assert "Atlas wasn't running then" in stuck[0]["stuck_reason"], stuck[0]


@dataclass(frozen=True)
class PreMeeting:
    id: str
    # Who comes besides the user, and the user's answer to the invite ("" when they organize it).
    others: tuple[str, ...]
    answer: str
    # How long before the meeting the clock moves to, in minutes; a brief is expected or not.
    before: tuple[int, ...]
    written: bool
    all_day: bool = False
    xfail: str = ""


PRE_MEETINGS = [
    PreMeeting("own-meeting-an-hour-before", ("teammate@acme.com",), "", (59,), True),
    PreMeeting(
        "own-meeting-not-sixty-one-minutes-before", ("teammate@acme.com",), "", (61,), False
    ),
    PreMeeting("own-meeting-just-before", ("teammate@acme.com",), "", (5,), True),
    PreMeeting("first-outside-meeting-a-day-before", ("buyer@globex.com",), "", (23 * 60,), True),
    PreMeeting(
        "first-outside-meeting-not-25-hours-before", ("buyer@globex.com",), "", (25 * 60,), False
    ),
    PreMeeting("accepted-invite", ("buyer@globex.com",), "accepted", (59,), True),
    PreMeeting("tentative-invite-gets-none", ("buyer@globex.com",), "tentative", (59,), False),
    PreMeeting("unanswered-invite-gets-none", ("buyer@globex.com",), "needsAction", (59,), False),
    PreMeeting("declined-invite-gets-none", ("buyer@globex.com",), "declined", (59,), False),
    PreMeeting("one-brief-for-one-meeting", ("teammate@acme.com",), "", (59, 30, 5), True),
]


@pytest.mark.parametrize("row", [param(row) for row in PRE_MEETINGS])
def test_a_pre_meeting_brief_comes_before_an_accepted_meeting(
    row: PreMeeting,
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    config.save_rep_timezone("UTC")
    rpc.call("brief.configure", {"morning": False})
    fake_openai.reply("Connected account reviewed privately; no useful result.")
    connect_google(rpc, browser, fake_google, ME)
    wait_calls(rpc, fake_openai, 1)
    start = datetime(2026, 10, 11, 15, tzinfo=UTC)
    attendees = [(ME, row.answer)] if row.answer else []
    attendees += [(other, "accepted") for other in row.others]
    fake_google.calendar(ME).add(
        Event(
            "call",
            "Pilot call",
            start,
            start + timedelta(hours=1),
            attendees,
            row.others[0] if row.answer else "",
        )
    )
    for _ in range(3):
        fake_openai.reply("Preparation for the pilot call.")
    for minutes in row.before:
        clock.now = start - timedelta(minutes=minutes)
        until(lambda: at_rest(rpc.call("task.list")["tasks"]))
    if not row.written:
        assert quiet_for(0.5, lambda: _pre_briefs(rpc))
    briefs = _pre_briefs(rpc) if not row.written else until(lambda: _pre_briefs(rpc))
    assert len(briefs) == (1 if row.written else 0), briefs


def _pre_briefs(rpc: Rpc) -> list[Json]:
    return [d for d in rpc.call("document.list")["documents"] if d["kind"] == "pre"]
