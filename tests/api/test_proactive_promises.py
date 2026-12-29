"""Ready meeting evidence reaches direct Atlas investigation before private outcome tracking."""

import time
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas.proactive.event_messages import FRESH_READ
from tests.api.conftest import FakeMeetingTranscriber
from tests.api.rpc import Rpc
from tests.api.test_meeting_promises import PARTS, recorded_meeting, wait_write_up
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.side_calls import is_write_up_parts_call
from tests.waits import HANG_GUARD


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"run_briefs": True, "observe_sources": True}


def test_ready_meeting_investigation_reads_the_current_corrected_transcript(
    rpc: Rpc,
    browser: TestClient,
    client: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    meeting_transcriber: FakeMeetingTranscriber,
) -> None:
    from atlas import paths

    paths.config_file().write_text("proactivity:\n  enabled: false\n")
    meeting_id, recording_id = recorded_meeting(rpc, browser, fake_google, meeting_transcriber)
    fake_openai.reply("## Outcome\nSend the written pricing, then follow acceptance.")
    fake_openai.reply(PARTS, when=is_write_up_parts_call)
    client.put(f"/recordings/{recording_id}/audio", content=b"audio")
    wait_write_up(rpc, meeting_id)
    rpc.call(
        "transcript.rename-speaker",
        {"recording_id": recording_id, "from_name": "Priya", "to_name": "Customer Priya"},
    )
    fake_openai.reply("Current corrected sources assessed quietly.")
    fake_openai.reply("Current connected sources assessed quietly.")
    paths.config_file().write_text("proactivity:\n  enabled: true\n")
    deadline = time.monotonic() + HANG_GUARD
    while not any(
        "meeting.write_up.ready" in str(request["input"]) for request in fake_openai.requests
    ):
        assert time.monotonic() < deadline
        time.sleep(0.02)
    request = next(
        request
        for request in fake_openai.requests
        if "meeting.write_up.ready" in str(request["input"])
    )
    assert "Customer Priya" in str(request["input"])
    assert "current_transcript" in str(request["input"])
    assert FRESH_READ in str(request["input"])
