"""The RPC driver's receipt drain includes turns completed before its task snapshot."""

import time
from typing import Any
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from tests.api.google_accounts import connect_google
from tests.api.rpc import Rpc
from tests.api.test_ws_approvals import card_of, decide, propose, updates_until_settled
from tests.api.tool_results import result_item
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall
from tests.waits import HANG_GUARD

# Observed through the step events a run without SendToUser streams; a chat's own run never
# sends them (docs/adr/2026-11-02-atlas-talks-only-through-send-to-user.md).
pytestmark = pytest.mark.usefixtures("streaming_chat")


@pytest.mark.parametrize("completed_before_snapshot", [True, False])
def test_a_completed_receipt_cannot_finish_the_next_submitted_turn(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    completed_before_snapshot: bool,
) -> None:
    connect_google(rpc, browser, fake_google, "sam@acmecloud.com")
    session, events = propose(
        fake_openai,
        rpc,
        {"to": ["priya@acme.com"], "subject": "Contract", "body": "Thursday works."},
    )
    hold = Hold()
    if completed_before_snapshot:
        hold.release()
    fake_openai.reply(hold, "Receipt finished.")
    decide(rpc, card_of(events), "approve")
    updates_until_settled(rpc)
    hold.wait_reached()
    if completed_before_snapshot:
        deadline = time.monotonic() + HANG_GUARD
        while True:
            tasks = rpc.call("task.list", {"session_id": session})["tasks"]
            if all(task["status"] not in {"ready", "running"} for task in tasks):
                break
            assert time.monotonic() < deadline

    call = rpc.call

    def release_after_snapshot(method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        result = call(method, params)
        if method == "task.list":
            hold.release()
        return result

    with patch.object(rpc, "call", side_effect=release_after_snapshot):
        rpc.settle_review_turns()
    fake_openai.reply(ToolCall("Read", {"path": "USER.md"}, call_id="call-2"))
    fake_openai.reply("Fresh turn finished.")

    fresh = rpc.submit(session, "Read my user file.")

    assert fresh[-1]["payload"]["text"] == "Fresh turn finished."
    assert result_item(fake_openai, "call-2")["call_id"] == "call-2"
    if completed_before_snapshot:
        assert any(
            event["type"] == "message.delta" and event["payload"]["text"] == "Receipt finished."
            for event in fresh
        )
