"""Find a time reads busy times: the user's own and each guest's on the selected calendar
account, with a guest Atlas can't see as null and a read it couldn't finish flagged, never an
error."""

from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.api.google_accounts import connect_google, connect_microsoft
from tests.api.rpc import Rpc, RpcError
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_microsoft import FakeMicrosoft
from tests.fakes.google_calendar import Event
from tests.fakes.outlook_calendar import OutlookEvent

type Json = dict[str, Any]

REP = "rep@example.com"
TEAM = "team@group.calendar.google.com"
WEEK = {"start": "2026-10-12T00:00:00Z", "end": "2026-10-17T00:00:00Z"}


def utc(day: int, hour: int) -> datetime:
    return datetime(2026, 10, day, hour, tzinfo=UTC)


def span(day: int, start: int, end: int) -> Json:
    return {"start": utc(day, start).isoformat(), "end": utc(day, end).isoformat()}


def free_busy(rpc: Rpc, attendees: list[str], **more: object) -> Json:
    return rpc.call("calendar.free_busy", {**WEEK, "attendees": attendees, **more})


def spans(read: list[Json] | None) -> list[tuple[datetime, datetime]] | None:
    if read is None:
        return None
    return [(datetime.fromisoformat(s["start"]), datetime.fromisoformat(s["end"])) for s in read]


def test_google_gives_the_reps_and_each_guests_busy_times(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    account = connect_google(rpc, browser, fake_google, REP)
    fake_google.calendar(REP).add(Event("e1", "Acme call", utc(13, 15), utc(13, 16)))
    fake_google.calendar(REP).lists(TEAM, "Team", "writer")
    fake_google.calendar(TEAM).add(Event("t1", "Team planning", utc(14, 17), utc(14, 18)))
    fake_google.busy("priya@acme.com", [(utc(13, 14), utc(13, 15))])

    read = free_busy(rpc, ["Priya@Acme.com", "raj@acme.com"])

    assert read["connection_id"] == account
    assert spans(read["mine"]) == [(utc(13, 15), utc(13, 16)), (utc(14, 17), utc(14, 18))]
    assert {who: spans(times) for who, times in read["guests"].items()} == {
        "priya@acme.com": [(utc(13, 14), utc(13, 15))],
        "raj@acme.com": None,
    }
    assert read["problems"] == []
    assert read["incomplete"] is False


def test_a_calendar_of_the_reps_google_couldnt_read_makes_the_read_partial(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    connect_google(rpc, browser, fake_google, REP)
    fake_google.calendar(REP).add(Event("e1", "Acme call", utc(13, 15), utc(13, 16)))
    fake_google.calendar(REP).lists(TEAM, "Team", "writer", refused=500)

    read = free_busy(rpc, [])

    assert spans(read["mine"]) == [(utc(13, 15), utc(13, 16))]
    assert read["incomplete"] is True
    assert read["problems"] == [
        "the calendar Team: Google couldn't say when it is busy (internalError), so these free"
        " times may overlap its events."
    ]


def test_a_google_refusal_is_a_problem_with_nothing_seen_not_an_error(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    connect_google(rpc, browser, fake_google, REP)
    refused = {"error": {"code": 403, "message": "Forbidden", "errors": [{"reason": "forbidden"}]}}
    fake_google.answer("POST", "www.googleapis.com", "/calendar/v3/freeBusy", refused, status=403)

    read = free_busy(rpc, ["priya@acme.com"])

    assert read["mine"] is None
    assert read["guests"] == {"priya@acme.com": None}
    assert read["incomplete"] is True
    assert len(read["problems"]) == 1


def test_microsoft_gives_busy_times_through_its_schedules(
    rpc: Rpc, browser: TestClient, fake_microsoft: FakeMicrosoft
) -> None:
    connect_microsoft(rpc, browser, fake_microsoft, REP)
    fake_microsoft.calendar(REP).add(
        OutlookEvent("own", "Own call", utc(13, 15), utc(13, 16), organizer=REP)
    )
    fake_microsoft.busy("priya@acme.com", [(utc(13, 14), utc(13, 15))])

    read = free_busy(rpc, ["priya@acme.com", "raj@acme.com"])

    assert spans(read["mine"]) == [(utc(13, 15), utc(13, 16))]
    assert spans(read["guests"]["priya@acme.com"]) == [(utc(13, 14), utc(13, 15))]
    assert read["guests"]["raj@acme.com"] is None
    assert read["incomplete"] is False


def test_the_reps_own_schedule_microsoft_couldnt_give_is_unseen_not_free(
    rpc: Rpc, browser: TestClient, fake_microsoft: FakeMicrosoft
) -> None:
    connect_microsoft(rpc, browser, fake_microsoft, REP)
    fake_microsoft.schedule_fails(REP, times=1)

    read = free_busy(rpc, [])

    assert read["mine"] is None
    assert read["incomplete"] is True
    assert read["problems"] == [
        "your calendar: Microsoft couldn't say when it is busy, so these free times may overlap"
        " its events."
    ]


def test_the_read_follows_the_calendar_account_the_rep_chose(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_microsoft: FakeMicrosoft,
) -> None:
    connect_google(rpc, browser, fake_google, REP)
    outlook = connect_microsoft(rpc, browser, fake_microsoft, "rep@contoso.com")
    fake_microsoft.busy("priya@acme.com", [(utc(13, 14), utc(13, 15))])

    rpc.call("calendar.select", {"connection_id": outlook})
    chosen = free_busy(rpc, ["priya@acme.com"])

    assert chosen["connection_id"] == outlook
    assert spans(chosen["guests"]["priya@acme.com"]) == [(utc(13, 14), utc(13, 15))]


def test_with_no_calendar_connected_nothing_is_seen(rpc: Rpc) -> None:
    read = free_busy(rpc, ["priya@acme.com"])

    assert read["connection_id"] is None
    assert read["mine"] is None
    assert read["guests"] == {"priya@acme.com": None}
    assert read["incomplete"] is True
    assert read["problems"] == ["No calendar is connected: connect Google or Microsoft."]


@pytest.mark.parametrize(
    "params",
    [
        {"attendees": [f"guest{n}@acme.com" for n in range(21)]},
        {"attendees": ["not an address"]},
        {"start": "2026-10-12T00:00:00Z", "end": "2026-12-31T00:00:00Z"},
        {"start": "2026-10-12T00:00:00Z", "end": "2026-10-12T00:00:00Z"},
    ],
)
def test_more_guests_or_a_longer_window_than_a_provider_answers_at_once_is_refused(
    rpc: Rpc, params: Json
) -> None:
    with pytest.raises(RpcError):
        rpc.call("calendar.free_busy", {**WEEK, "attendees": [], **params})
