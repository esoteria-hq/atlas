"""Unscheduled recordings remain named and reachable independently of a calendar provider."""

import hashlib
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient

from tests.api.google_accounts import connect_google
from tests.api.rpc import Rpc
from tests.fakes.fake_google import FakeGoogle


def test_off_calendar_name_changes_without_changing_capture_or_chat(rpc: Rpc) -> None:
    params = {
        "recording_id": str(uuid4()),
        "title": "Zoom meeting",
        "started_at": "2026-10-10T09:00:00Z",
        "ended_at": "2026-10-10T10:00:00Z",
        "sha256": hashlib.sha256(b"audio").hexdigest(),
    }
    record = rpc.call("recording.register", params)["recording"]
    renamed = rpc.call(
        "recording.rename", {"recording_id": record["id"], "title": "Acme pricing call"}
    )
    assert renamed["meeting"]["id"] == record["meeting_id"]
    assert renamed["meeting"]["off_calendar"] is True
    again = rpc.call("recording.register", params)["recording"]
    assert again["title"] == "Acme pricing call"
    read = rpc.call(
        "calendar.list", {"start": "2026-10-10T00:00:00Z", "end": "2026-10-11T00:00:00Z"}
    )
    assert read["meetings"][0]["title"] == "Acme pricing call"


def test_calendar_outage_does_not_hide_saved_calls(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    connect_google(rpc, browser, fake_google, "rep@example.com")
    params = {
        "recording_id": str(uuid4()),
        "title": "Zoom meeting",
        "started_at": "2026-10-10T09:00:00Z",
        "ended_at": "2026-10-10T10:00:00Z",
        "sha256": hashlib.sha256(b"audio").hexdigest(),
    }
    record = rpc.call("recording.register", params)["recording"]
    fake_google.revoke_sign_in("rep@example.com")
    read = rpc.call(
        "calendar.list", {"start": "2026-10-10T00:00:00Z", "end": "2026-10-11T00:00:00Z"}
    )
    assert [m["id"] for m in read["meetings"]] == [record["meeting_id"]]
    assert read["calendar_problem"]


@pytest.mark.parametrize("failure", [httpx.ConnectError, httpx.ReadTimeout])
def test_transport_outage_keeps_a_scheduled_recording(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    monkeypatch: pytest.MonkeyPatch,
    failure: type[httpx.RequestError],
) -> None:
    connect_google(rpc, browser, fake_google, "rep@example.com")
    meeting = rpc.call(
        "calendar.create",
        {"title": "Buyer call", "start": "2026-10-10T09:00:00Z", "end": "2026-10-10T10:00:00Z"},
    )["meeting"]
    rpc.call(
        "recording.register",
        {
            "recording_id": str(uuid4()),
            "meeting_id": meeting["id"],
            "title": "Buyer call",
            "started_at": "2026-10-10T09:00:00Z",
            "ended_at": "2026-10-10T10:00:00Z",
            "sha256": hashlib.sha256(b"audio").hexdigest(),
        },
    )
    original = fake_google.handle_async_request

    async def disconnected(request: httpx.Request) -> httpx.Response:
        if "/calendar/v3/" in request.url.path:
            raise failure("offline", request=request)
        return await original(request)

    monkeypatch.setattr(fake_google, "handle_async_request", disconnected)
    read = rpc.call(
        "calendar.list", {"start": "2026-10-10T00:00:00Z", "end": "2026-10-11T00:00:00Z"}
    )
    assert read["calendar_problem"]
    assert read["meetings"][0]["id"] == meeting["id"]
    assert rpc.call("meeting.get", {"meeting_id": meeting["id"]})["recording"]
