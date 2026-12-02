"""Execution cards expose actual reviews without leaking internal requested-work receipts."""

import time

import pytest
from fastapi.testclient import TestClient

from tests.api.google_accounts import connect_google
from tests.api.rpc import Rpc
from tests.api.test_routine_cards import wait_for_card
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.waits import HANG_GUARD


@pytest.mark.parametrize("needs_approval", [False, True])
def test_requested_file_followup_only_shows_a_review_when_one_is_needed(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    needs_approval: bool,
) -> None:
    google = connect_google(rpc, browser, fake_google, "rep@acme.com")
    fake_google.answer("POST", "docs.googleapis.com", "/v1/documents", {"documentId": "plan-1"})
    fake_openai.reply("The renewal context is ready.")
    routine = rpc.call(
        "routine.save",
        {
            "name": "Renewal context",
            "instruction": "Review renewal context",
            "trigger": {"kind": "schedule", "cron": "0 9 * * 1", "timezone": "UTC"},
        },
    )["routine"]
    owner = rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"]
    wait_for_card(rpc, owner, "completed")
    fake_openai.reply(
        ToolCall(
            "RunGoogleMethod",
            {
                "method": "docs.documents.create",
                "parameters": {},
                "body": {"title": "Renewal plan"},
                "summary": "Create the requested renewal plan",
            },
        )
    )
    fake_openai.reply("The plan is ready.")
    asked = "Create a private Google document called Renewal plan."
    if needs_approval:
        rpc.call(
            "permission_levels.set",
            {"connection_id": google, "action": "RunGoogleMethod", "level": "needs_approval"},
        )
    followup = rpc.call("execution.ask", {"task_id": owner, "text": asked})
    deadline = time.monotonic() + HANG_GUARD
    while True:
        card = rpc.call("execution.get", {"task_id": owner})["card"]
        work = next((item for item in card["followups"] if item["id"] == followup["task_id"]), None)
        if work is not None and work.get("status") in {"completed", "waiting", "failed"}:
            break
        assert time.monotonic() < deadline
        time.sleep(0.02)
    assert card["id"] == owner
    assert work is not None
    if needs_approval:
        assert (work["status"], work["wait_reason"]) == ("waiting", "approval")
        [pending] = rpc.call("approval.list")["cards"]
        assert [review["id"] for review in card["reviews"]] == [pending["id"]]
        assert fake_google.calls("docs.googleapis.com") == []
    else:
        assert work["status"] == "completed", work
        assert len(fake_google.calls("docs.googleapis.com")) == 1
        assert rpc.call("approval.list")["cards"] == []
        assert card["reviews"] == []
        assert not any(
            part["kind"] == "approval"
            for message in card["discussion"]
            for part in message["parts"]
        )
