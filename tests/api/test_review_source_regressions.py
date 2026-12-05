"""Installed source coverage survives pagination and admits exact Drive change routines."""

import json
import time
from contextlib import closing
from datetime import UTC, timedelta
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from atlas import paths
from atlas.api.google_observers import position_key
from atlas.integrations import google_channel_bindings as channels
from atlas.store import db, source_wakes
from tests.api.model_calls import wait_calls
from tests.api.rpc import Rpc, RpcError
from tests.api.test_google_events import ROUTE as GOOGLE_ROUTE
from tests.api.test_google_events import configured as google_configured
from tests.api.test_graph_events import configured as graph_configured
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_microsoft import FakeMicrosoft
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.google_data import DriveFile
from tests.waits import HANG_GUARD


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"observe_sources": True}


def test_whole_drive_coverage_accepts_an_exact_file_change_routine(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    fake_google.answer(
        "GET", "www.googleapis.com", "/drive/v3/changes/startPageToken", {"startPageToken": "1"}
    )
    fake_google.answer(
        "GET", "www.googleapis.com", "/drive/v3/changes", {"changes": [], "newStartPageToken": "1"}
    )
    account = google_configured(rpc, browser, fake_google, fake_openai, "drive", ["my-drive"])
    # Google tells Atlas of the drive's changes: its binding has a callback and a live channel.
    bound = paths.credentials_dir() / ("google-event-" + GOOGLE_ROUTE + ".json")
    binding = json.loads(bound.read_text())
    binding["callback_url"] = "https://atlas.example.com/events/google/" + GOOGLE_ROUTE
    bound.write_text(json.dumps(binding))
    channels.save(
        channels.Channel(
            "e" * 32,
            GOOGLE_ROUTE,
            "my-drive",
            "res-1",
            "channel-token",
            clock().timestamp() + 86400,
            account,
            1,
        )
    )
    deadline = time.monotonic() + HANG_GUARD
    while not any(
        source["product"] == "Drive" and source["state"] == "monitoring"
        for source in rpc.call("source.list")["connections"]
    ):
        assert time.monotonic() < deadline
        time.sleep(0.02)

    fake_google.drive("rep@acme.com").add(  # allow-word: rep
        DriveFile(
            "proposal-id",
            "Proposal",
            "application/vnd.google-apps.document",
            text="The buyer approved phase two in this proposal.",
        )
    )
    saved = rpc.call(
        "routine.save",
        {
            "name": "Proposal changed",
            "instruction": "Prepare the next step when this proposal changes.",
            "trigger": {
                "kind": "event",
                "source": "google.drive",
                "connection_id": account,
                "resource": "proposal-id",
            },
        },
    )["routine"]

    assert saved["trigger"]["resource"] == "proposal-id"
    fake_google.answer(
        "GET",
        "www.googleapis.com",
        "/drive/v3/changes",
        {"changes": [{"fileId": "proposal-id"}], "newStartPageToken": "2"},
    )
    fake_openai.reply("Prepared the proposal's next step quietly.")
    with closing(db.connect()) as database:
        source_wakes.wake(
            database, account, position_key(GOOGLE_ROUTE, "my-drive"), clock().timestamp()
        )

    wait_calls(rpc, fake_openai, 2)

    assert "buyer approved phase two" in str(fake_openai.requests[-1]["input"])


def test_a_drive_file_routine_saves_again_unchanged_while_google_is_unreachable(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    account = google_configured(rpc, browser, fake_google, fake_openai, "drive", ["my-drive"])
    fake_google.drive("rep@acme.com").add(  # allow-word: rep
        DriveFile("proposal-id", "Proposal", "application/vnd.google-apps.document")
    )

    def on(resource: str, name: str) -> dict[str, Any]:
        return {
            "name": name,
            "instruction": "Prepare the next step when this proposal changes.",
            "enabled": False,
            "trigger": {
                "kind": "event",
                "source": "google.drive",
                "connection_id": account,
                "resource": resource,
            },
        }

    saved = rpc.call("routine.save", on("proposal-id", "Proposal changed"))["routine"]

    async def unreachable(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("Google is unreachable", request=request)

    monkeypatch.setattr(fake_google, "handle_async_request", unreachable)
    renamed = rpc.call(
        "routine.save",
        {
            **on("proposal-id", "The proposal changed"),
            "id": saved["id"],
            "expected_revision": saved["revision"],
        },
    )["routine"]
    with pytest.raises(RpcError) as refused:
        rpc.call("routine.save", on("pricing-id", "Pricing changed"))

    assert renamed["name"] == "The proposal changed"
    assert refused.value.message.startswith(
        "Atlas couldn't look at the file in Google Drive just now"
    )


def test_outlook_meetings_beyond_the_first_calendar_page_still_wake_before_start(
    rpc: Rpc,
    browser: TestClient,
    fake_microsoft: FakeMicrosoft,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    starts = (clock() + timedelta(hours=2)).astimezone(UTC)
    event: dict[str, Any] = {
        "id": "last-page-meeting",
        "subject": "Buyer meeting on the second page",
        "start": {"dateTime": starts.isoformat(), "timeZone": "UTC"},
        "end": {"dateTime": (starts + timedelta(hours=1)).isoformat(), "timeZone": "UTC"},
        "isCancelled": False,
        "attendees": [],
    }
    fake_microsoft.answer(
        "GET",
        "/me/calendarView",
        {
            "value": [],
            "@odata.nextLink": "https://graph.microsoft.com/v1.0/me/calendarView?$skiptoken=second",
        },
    )
    fake_microsoft.answer_page("/me/calendarView", "second", {"value": [event]})
    fake_microsoft.answer("GET", "/me/events/last-page-meeting", event)
    fake_microsoft.answer(
        "GET",
        "/me/calendarView/delta",
        {"value": [], "@odata.deltaLink": "https://graph.microsoft.com/v1.0/calendar-delta"},
    )
    graph_configured(rpc, browser, fake_microsoft, fake_openai)
    deadline = time.monotonic() + HANG_GUARD
    while not fake_microsoft.calls("/me/calendarView/delta"):
        assert time.monotonic() < deadline
        time.sleep(0.02)
    time.sleep(0.6)
    fake_openai.reply("Prepared for the buyer meeting quietly.")

    clock.now += timedelta(hours=1, minutes=50)

    wait_calls(rpc, fake_openai, 2)
    assert "Buyer meeting on the second page" in str(fake_openai.requests[-1]["input"])
