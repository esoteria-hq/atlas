"""Outlook calendar event parsing tolerates explicit JSON nulls from Microsoft Graph."""

from datetime import UTC, datetime

import httpx
import pytest

from atlas.integrations import outlook_calendar
from atlas.integrations.calendar_types import Attendee

pytestmark = pytest.mark.anyio

START = datetime(2026, 12, 13, 9, 0, tzinfo=UTC)
END = datetime(2026, 12, 13, 10, 0, tzinfo=UTC)


@pytest.mark.parametrize(
    ("overrides", "expected_organizer", "expected_attendees"),
    [
        ({"organizer": None, "attendees": None}, "", []),
        ({"organizer": {"emailAddress": None}, "attendees": None}, "", []),
        (
            {"organizer": {"emailAddress": {"address": "host@example.com"}}, "attendees": None},
            "host@example.com",
            [],
        ),
        (
            {
                "organizer": {"emailAddress": {"address": "host@example.com"}},
                "attendees": [{"emailAddress": None, "status": None}],
            },
            "host@example.com",
            [Attendee("", "needsAction", "")],
        ),
    ],
)
async def test_events_tolerates_null_organizer_attendees_and_nested_objects(
    overrides: dict[str, object],
    expected_organizer: str,
    expected_attendees: list[Attendee],
) -> None:
    payload = {
        "value": [
            {
                "id": "evt-1",
                "subject": "Weekly sync",
                "start": {"dateTime": "2026-12-13T09:00:00", "timeZone": "UTC"},
                "end": {"dateTime": "2026-12-13T10:00:00", "timeZone": "UTC"},
                "isAllDay": False,
                "location": None,
                "bodyPreview": None,
                "onlineMeeting": None,
                "responseStatus": None,
                "webLink": None,
                "originalStartTimeZone": None,
                **overrides,
            }
        ]
    }
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda _: httpx.Response(200, json=payload))
    ) as http:
        listing = await outlook_calendar.events(http, "token", start=START, end=END)

    assert len(listing.events) == 1
    parsed = listing.events[0]
    assert parsed.event_id == "evt-1"
    assert parsed.organizer == expected_organizer
    assert parsed.attendees == expected_attendees
