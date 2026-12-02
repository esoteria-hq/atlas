"""ListCalendarEvents hands the model what an invitation says: its description, cut to a length,
marked as other people's words, and each guest's name where the calendar gives one, from Google
and from Outlook alike (a reading can tell who someone it only met is)."""

from typing import Any

from fastapi.testclient import TestClient

from atlas import config
from atlas.tools.untrusted import FROM_OTHERS
from tests.api import test_ws_calendar as google_chat
from tests.api import test_ws_microsoft_calendar_files as outlook_chat
from tests.api.google_accounts import connect_google, connect_microsoft
from tests.api.rpc import Rpc
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_microsoft import FakeMicrosoft
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.google_calendar import Event
from tests.fakes.outlook_calendar import OutlookEvent

type Json = dict[str, Any]

USERS_ADDRESS = "vivek@esoteria.ai"
WORDS = "Rahul Mehta (COO, Northwind) signs off the pilot budget."
GUESTS = [("Priya Shah <priya@northwind.com>", "accepted"), ("rahul@northwind.com", "needsAction")]


def test_a_google_events_description_and_guests_names_reach_the_model(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    config.save_rep_timezone("UTC")
    connect_google(rpc, browser, fake_google, USERS_ADDRESS)
    fake_google.calendar(USERS_ADDRESS).add(
        Event(
            "review",
            "Northwind pilot review",
            google_chat.utc(9, 16),
            google_chat.utc(9, 17),
            attendees=GUESTS,
            description=WORDS,
        )
    )

    result, _ = google_chat.run_tool(
        fake_openai, rpc, "ListCalendarEvents", {"start": "2026-10-09", "end": "2026-10-10"}
    )

    [event] = result["events"]
    assert event["description"] == WORDS
    assert event["attendees"] == [
        {"email": "priya@northwind.com", "name": "Priya Shah", "response": "accepted"},
        {"email": "rahul@northwind.com", "response": "needsAction"},
    ]
    assert result["untrusted"] == FROM_OTHERS


def test_a_long_description_is_cut(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    config.save_rep_timezone("UTC")
    connect_google(rpc, browser, fake_google, USERS_ADDRESS)
    fake_google.calendar(USERS_ADDRESS).add(
        Event(
            "agenda",
            "Long agenda",
            google_chat.utc(9, 16),
            google_chat.utc(9, 17),
            description="a" * 5_000,
        )
    )

    result, _ = google_chat.run_tool(
        fake_openai, rpc, "ListCalendarEvents", {"start": "2026-10-09", "end": "2026-10-10"}
    )

    [event] = result["events"]
    assert event["description"].startswith("a" * 2_000 + "\n[Cut: 3000 more characters.]")


def test_an_outlook_events_description_and_guests_names_reach_the_model(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_microsoft: FakeMicrosoft
) -> None:
    config.save_rep_timezone("UTC")
    connect_microsoft(rpc, browser, fake_microsoft, outlook_chat.OUTLOOK)
    fake_microsoft.calendar(outlook_chat.OUTLOOK).add(
        OutlookEvent(
            "ev-1",
            "Northwind pilot review",
            outlook_chat.utc(9, 16),
            outlook_chat.utc(9, 17),
            attendees=[
                ("Priya Shah <priya@northwind.com>", "accepted"),
                ("rahul@northwind.com", "none"),
            ],
            description=WORDS,
        )
    )

    result, _ = outlook_chat.run_tool(
        fake_openai, rpc, "ListCalendarEvents", {"start": "2026-10-09", "end": "2026-10-10"}
    )

    [event] = result["events"]
    assert event["description"] == WORDS
    assert event["attendees"] == [
        {"email": "priya@northwind.com", "name": "Priya Shah", "response": "accepted"},
        {"email": "rahul@northwind.com", "response": "needsAction"},
    ]
    assert result["untrusted"] == FROM_OTHERS
