"""The real Calendar page reads and creates on the connected account's primary calendar."""

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from tests.api.google_accounts import connect_google, connect_microsoft
from tests.api.rpc import Rpc, RpcError
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_microsoft import FakeMicrosoft
from tests.fakes.google_calendar import Event
from tests.fakes.outlook_calendar import OutlookEvent


def test_calendar_page_reads_connected_google(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    account = connect_google(rpc, browser, fake_google, "rep@example.com")
    fake_google.calendar("rep@example.com").add(
        Event(
            "call",
            "Buyer call",
            datetime(2026, 10, 10, 9, tzinfo=UTC),
            datetime(2026, 10, 10, 10, tzinfo=UTC),
            meet_link="https://meet.google.com/abc-defg-hij",
        )
    )
    result = rpc.call(
        "calendar.list", {"start": "2026-10-10T00:00:00Z", "end": "2026-10-11T00:00:00Z"}
    )
    assert result["connection_id"] == account
    assert result["calendar"] == "connected"
    assert [m["title"] for m in result["meetings"]] == ["Buyer call"]
    meeting = rpc.call("meeting.get", {"meeting_id": result["meetings"][0]["id"]})
    assert meeting["meeting"]["join_url"] == "https://meet.google.com/abc-defg-hij"
    assert meeting["recording"] is None


@pytest.mark.parametrize("provider", ["google", "microsoft"])
def test_a_meeting_names_who_organizes_it(
    provider: str,
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_microsoft: FakeMicrosoft,
) -> None:
    start = datetime(2026, 10, 10, 9, tzinfo=UTC)
    end = datetime(2026, 10, 10, 10, tzinfo=UTC)
    guests = [("rep@example.com", "accepted"), ("ana@acme.com", "accepted")]
    if provider == "google":
        connect_google(rpc, browser, fake_google, "rep@example.com")
        fake_google.calendar("rep@example.com").add(
            Event("in", "Their call", start, end, guests, "buyer@acme.com")
        )
    else:
        connect_microsoft(rpc, browser, fake_microsoft, "rep@example.com")
        fake_microsoft.calendar("rep@example.com").add(
            OutlookEvent("in", "Their call", start, end, guests, "buyer@acme.com")
        )
    listed = rpc.call(
        "calendar.list", {"start": "2026-10-10T00:00:00Z", "end": "2026-10-11T00:00:00Z"}
    )["meetings"]

    assert [m["organizer"] for m in listed] == ["buyer@acme.com"]
    detail = rpc.call("meeting.get", {"meeting_id": listed[0]["id"]})["meeting"]
    assert detail["organizer"] == "buyer@acme.com"


@pytest.mark.parametrize("provider", ["google", "microsoft"])
def test_only_meetings_the_rep_accepted_or_organizes_are_accepted(
    provider: str,
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_microsoft: FakeMicrosoft,
) -> None:
    start = datetime(2026, 10, 10, 9, tzinfo=UTC)
    end = datetime(2026, 10, 10, 10, tzinfo=UTC)
    # The rep's answer to each invite, in Google's words and in Graph's.
    invites = {
        "Yes call": ("accepted", "accepted"),
        "Maybe call": ("tentative", "tentativelyAccepted"),
        "Unanswered call": ("needsAction", "notResponded"),
        "Declined call": ("declined", "declined"),
    }
    if provider == "google":
        connect_google(rpc, browser, fake_google, "rep@example.com")
        fake_google.calendar("rep@example.com").add(
            Event("own", "Own call", start, end, attendees=[("buyer@acme.com", "accepted")]),
            *(
                Event(title[:3], title, start, end, [("rep@example.com", google)], "buyer@acme.com")
                for title, (google, _) in invites.items()
            ),
        )
    else:
        connect_microsoft(rpc, browser, fake_microsoft, "rep@example.com")
        fake_microsoft.calendar("rep@example.com").add(
            OutlookEvent("own", "Own call", start, end, organizer="rep@example.com"),
            *(
                OutlookEvent(
                    title[:3], title, start, end, [("rep@example.com", graph)], "buyer@acme.com"
                )
                for title, (_, graph) in invites.items()
            ),
        )
    meetings = rpc.call(
        "calendar.list", {"start": "2026-10-10T00:00:00Z", "end": "2026-10-11T00:00:00Z"}
    )["meetings"]
    assert {m["title"] for m in meetings if m["accepted"]} == {"Own call", "Yes call"}
    assert {m["title"] for m in meetings if m["declined"]} == {"Declined call"}


@pytest.mark.parametrize("provider", ["google", "microsoft"])
def test_new_meeting_creates_on_the_connected_calendar(
    provider: str,
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_microsoft: FakeMicrosoft,
) -> None:
    account = (
        connect_google(rpc, browser, fake_google, "rep@example.com")
        if provider == "google"
        else connect_microsoft(rpc, browser, fake_microsoft, "rep@example.com")
    )
    params = {
        "request_id": str(uuid4()),
        "connection_id": account,
        "title": "Buyer call",
        "start": "2026-10-10T09:00:00Z",
        "end": "2026-10-10T10:00:00Z",
        "attendees": ["buyer@example.com"],
        "conference": True,
    }
    result = rpc.call("calendar.create", params)
    assert rpc.call("calendar.create", params) == result
    assert result["meeting"]["title"] == "Buyer call"
    assert result["meeting"]["join_url"].startswith("https://")
    assert rpc.call("approval.list")["cards"] == []
    changes = (
        fake_google.calendar("rep@example.com").changes
        if provider == "google"
        else fake_microsoft.calendar("rep@example.com").changes
    )
    assert len(changes) == 1


def test_calendar_uses_one_account_and_persists_the_selection(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_microsoft: FakeMicrosoft,
) -> None:
    google = connect_google(rpc, browser, fake_google, "rep@example.com")
    microsoft = connect_microsoft(rpc, browser, fake_microsoft, "rep@contoso.com")
    params = {"start": "2026-10-10T00:00:00Z", "end": "2026-10-11T00:00:00Z"}
    assert rpc.call("calendar.list", params)["connection_id"] == google
    rpc.call("calendar.select", {"connection_id": microsoft})
    assert rpc.call("calendar.list", params)["connection_id"] == microsoft


def test_no_connected_calendar_and_invalid_times(rpc: Rpc) -> None:
    result = rpc.call(
        "calendar.list", {"start": "2026-10-10T00:00:00Z", "end": "2026-10-11T00:00:00Z"}
    )
    assert result["calendar"] == "off"
    assert result["meetings"] == []
    with pytest.raises(RpcError, match="-32602"):
        rpc.call("calendar.list", {"start": "2026-10-11T00:00:00Z", "end": "2026-10-10T00:00:00Z"})


def test_meeting_detail_refreshes_invite_and_keeps_it_after_deletion(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
) -> None:
    connect_google(rpc, browser, fake_google, "rep@example.com")
    meeting = rpc.call(
        "calendar.create",
        {
            "title": "Buyer call",
            "start": "2026-11-10T09:00:00Z",
            "end": "2026-11-10T10:00:00Z",
        },
    )["meeting"]
    box = fake_google.calendar("rep@example.com")
    box.events[0].title = "Revised buyer call"
    box.events[0].meet_link = "https://meet.google.com/new-link"
    detail = rpc.call("meeting.get", {"meeting_id": meeting["id"]})["meeting"]
    assert detail["title"] == "Revised buyer call"
    assert detail["join_url"] == "https://meet.google.com/new-link"
    box.events.clear()
    assert rpc.call("meeting.get", {"meeting_id": meeting["id"]})["meeting"] == detail


def test_join_link_in_a_calendar_location_is_available_for_a_zoom_invite(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
) -> None:
    connect_google(rpc, browser, fake_google, "rep@example.com")
    meeting = rpc.call(
        "calendar.create",
        {
            "title": "Zoom buyer call",
            "start": "2026-10-10T09:00:00Z",
            "end": "2026-10-10T10:00:00Z",
            "conference": False,
            "location": "https://us02web.zoom.us/j/123456789?pwd=room",
        },
    )["meeting"]
    assert meeting["join_url"] == "https://us02web.zoom.us/j/123456789?pwd=room"


def test_invalid_guest_returns_actionable_guidance_without_schema_or_input(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    connect_google(rpc, browser, fake_google, "rep@example.com")
    with pytest.raises(RpcError) as refused:
        rpc.call(
            "calendar.create",
            {
                "title": "Private buyer planning",
                "start": "2026-10-20T10:00:00Z",
                "end": "2026-10-20T10:30:00Z",
                "attendees": ["not-an-email"],
            },
        )
    assert refused.value.code == -32602
    assert refused.value.message == "Use an email address for each attendee."
    assert fake_google.calendar("rep@example.com").changes == []
    assert fake_google.calendar("rep@example.com").events == []


def test_an_invite_sent_from_find_a_time_is_on_what_atlas_did(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
) -> None:
    # Live 2026-10-20 an invite that reached a guest left no record.
    connect_google(rpc, browser, fake_google, "rep@example.com")
    meeting = rpc.call(
        "calendar.create",
        {
            "title": "Atlas test: invite check",
            "start": "2026-10-21T04:30:00Z",
            "end": "2026-10-21T05:00:00Z",
            "attendees": ["guest@example.com"],
        },
    )["meeting"]

    records = rpc.call("trail.list", {"words": "invite check", "limit": 5})["records"]
    assert [(r["text"], r["by"], r["link"]) for r in records] == [
        (
            "Invited guest@example.com to “Atlas test: invite check”",
            {"kind": "yes", "name": None},
            {"to": "meeting", "id": meeting["id"], "tab": None},
        )
    ]
