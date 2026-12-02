"""When a reader can't read a span of changes, it keeps a Gap (when, why, whether recovered) and
recovers what it can: Drive's expired change token reads what was modified since; Graph's
transcript notices that lapsed are said to be unread."""

import json
import time
from contextlib import closing
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas import paths
from atlas.api.google_observers import position_key
from atlas.integrations.google_event_bindings import WHOLE_DRIVE
from atlas.store import db, gaps, source_wakes
from tests.api.model_calls import wait_calls
from tests.api.rpc import Rpc
from tests.api.test_google_events import ROUTE as GOOGLE_ROUTE
from tests.api.test_google_events import configured as google_configured
from tests.api.test_graph_events import ROUTE as GRAPH_ROUTE
from tests.api.test_graph_events import configured as graph_configured
from tests.api.test_graph_events import notification
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_microsoft import FakeMicrosoft
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.google_data import DriveFile
from tests.trace_command_cases import atlas
from tests.waits import HANG_GUARD

DRIVE = "www.googleapis.com"


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"observe_sources": True}


def _gaps() -> list[gaps.Gap]:
    with closing(db.connect()) as database:
        return gaps.listed(database)


def test_drives_expired_change_token_is_a_gap_recovered_from_what_was_modified_since(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    isolated_home: Path,
) -> None:
    fake_google.answer("GET", DRIVE, "/drive/v3/changes/startPageToken", {"startPageToken": "1"})
    fake_google.answer_page(
        "GET", DRIVE, "/drive/v3/changes", "1", {"newStartPageToken": "2", "changes": []}
    )
    fake_google.answer_page(
        "GET", DRIVE, "/drive/v3/changes", "2", {"error": {"code": 410}}, status=410
    )
    fake_google.answer("GET", DRIVE, "/drive/v3/files", {"files": [{"id": "plan-a"}]})
    fake_google.drive("rep@acme.com").add(
        DriveFile("plan-a", "Plan A", "application/vnd.google-apps.document", text="Plan A moved.")
    )
    account = google_configured(rpc, browser, fake_google, fake_openai, "drive", [WHOLE_DRIVE])
    deadline = time.monotonic() + HANG_GUARD
    while not any(call.url.params.get("pageToken") == "1" for call in fake_google.calls(DRIVE)):
        assert time.monotonic() < deadline
        time.sleep(0.05)
    fake_openai.reply("Plan A moved; nothing for the user.")

    with closing(db.connect()) as database:
        source_wakes.wake(
            database, account, position_key(GOOGLE_ROUTE, WHOLE_DRIVE), clock().timestamp()
        )
    wait_calls(rpc, fake_openai, 2)

    assert "Plan A moved." in str(fake_openai.requests[-1]["input"])
    [gap] = _gaps()
    assert (gap.source, gap.resource, gap.recovered) == ("drive", WHOLE_DRIVE, "yes")
    assert "expired" in gap.cause
    said = atlas(isolated_home, "trace", "why", "--source", "drive")
    assert f"a Gap of google drive {WHOLE_DRIVE}" in said and "recovered: yes" in said


def test_lapsed_transcript_notices_are_a_gap_no_read_recovers(
    rpc: Rpc, browser: TestClient, fake_microsoft: FakeMicrosoft, fake_openai: FakeOpenAI
) -> None:
    graph_configured(rpc, browser, fake_microsoft, fake_openai)
    binding_path = paths.credentials_dir() / ("graph-event-" + GRAPH_ROUTE + ".json")
    binding = json.loads(binding_path.read_text())
    binding.update(
        product="transcripts", resource="users/rep-guid/onlineMeetings/getAllTranscripts"
    )
    binding_path.write_text(json.dumps(binding))

    lapsed = notification(
        lifecycleEvent="missed", resource=None, changeType=None, resourceData=None
    )
    assert browser.post("/events/graph/" + GRAPH_ROUTE, json=lapsed).status_code == 202

    [gap] = _gaps()
    assert (gap.source, gap.recovered) == ("transcripts", "no")
