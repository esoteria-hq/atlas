"""Outlook calendar time zones in chat: an event's own zone as Graph names it (a Windows name)
shown beside the user's, and free time kept to the working hours Outlook gives, in their zone."""

from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas import config
from tests.api.google_accounts import connect_microsoft
from tests.api.rpc import Rpc
from tests.api.test_ws_microsoft_calendar_files import OUTLOOK, run_tool, utc
from tests.fakes.fake_microsoft import FakeMicrosoft
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.outlook_calendar import OutlookEvent

type Json = dict[str, Any]

LA = "America/Los_Angeles"
PACIFIC_WORKDAYS: Json = {
    "daysOfWeek": ["monday", "tuesday", "wednesday", "thursday", "friday"],
    "startTime": "08:00:00.0000000",
    "endTime": "17:00:00.0000000",
    "timeZone": {"name": "Pacific Standard Time"},
}


@pytest.fixture(autouse=True)
def connected(rpc: Rpc, browser: TestClient, fake_microsoft: FakeMicrosoft) -> str:
    config.save_rep_timezone("America/New_York")
    return connect_microsoft(rpc, browser, fake_microsoft, OUTLOOK)


def test_an_outlook_events_own_zone_is_shown_beside_the_users(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_microsoft: FakeMicrosoft
) -> None:
    fake_microsoft.calendar(OUTLOOK).add(
        OutlookEvent(
            "ev-1", "Welcome", utc(9, 16, 15), utc(9, 16, 45), zone="Pacific Standard Time"
        )
    )

    result, _ = run_tool(
        fake_openai, rpc, "ListCalendarEvents", {"start": "2026-10-09", "end": "2026-10-10"}
    )

    [event] = result["events"]
    assert event["in_its_zone"] == {
        "zone": LA,
        "start": "2026-10-09T09:15:00-07:00",
        "end": "2026-10-09T09:45:00-07:00",
    }


def test_free_time_keeps_to_the_working_hours_outlook_gives_in_their_zone(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_microsoft: FakeMicrosoft
) -> None:
    fake_microsoft.calendar(OUTLOOK).working_hours = PACIFIC_WORKDAYS

    result, _ = run_tool(
        fake_openai,
        rpc,
        "FindFreeTime",
        {"start": "2026-10-09T10:00:00", "end": "2026-10-10T13:00:00", "duration_minutes": 60},
    )

    # Friday 8:00 to 17:00 Pacific; Saturday isn't a working day.
    assert result["free"] == [
        {"start": "2026-10-09T11:00:00-04:00", "end": "2026-10-09T20:00:00-04:00"}
    ]
    assert result["working_hours"] == {
        "days": ["monday", "tuesday", "wednesday", "thursday", "friday"],
        "start": "08:00",
        "end": "17:00",
        "zone": LA,
    }
    zone = config.calendar_timezone()
    assert zone is not None and zone.key == LA


def test_free_time_asked_outside_working_hours_spans_the_whole_window(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_microsoft: FakeMicrosoft
) -> None:
    fake_microsoft.calendar(OUTLOOK).working_hours = PACIFIC_WORKDAYS

    result, _ = run_tool(
        fake_openai,
        rpc,
        "FindFreeTime",
        {
            "start": "2026-10-09T21:00:00",
            "end": "2026-10-09T23:00:00",
            "duration_minutes": 60,
            "working_hours": False,
        },
    )

    assert result["free"] == [
        {"start": "2026-10-09T21:00:00-04:00", "end": "2026-10-09T23:00:00-04:00"}
    ]
    assert "working_hours" not in result
