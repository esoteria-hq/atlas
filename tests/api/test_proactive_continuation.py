"""Ambient pending work reuses its private continuation and source changes can finish it early."""

import json
import time
from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.api.google_accounts import connect_google
from tests.api.open_item_writes import file_call
from tests.api.routine_tool_calls import creates
from tests.api.rpc import Rpc
from tests.api.test_source_observers import gmail_tells_atlas
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall
from tests.fakes.google_data import Mail
from tests.waits import HANG_GUARD


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"observe_sources": True}


def test_the_outcome_check_is_not_duplicated_by_another_automatic_routine(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    fake_google.mailbox("rep@acme.com").add(
        Mail(
            "promised-po",
            sender="Customer <buyer@acme.com>",
            subject="PO tomorrow",
            text="I will send the PO tomorrow.",
            received=int(clock().timestamp() * 1000),
        )
    )
    fake_openai.reply(
        ToolCall(
            "UpdateOpenItems",
            file_call(
                {
                    "action": "add",
                    "goal_key": "customer-po",
                    "text": "The customer promised a PO.",
                    "done_when": "The promised PO is verified.",
                    "next": "Read current customer mail.",
                    "waiting_on": "them",
                    "check_at": clock().timestamp() + 86400,
                    "evidence": "Current customer context explicitly expects the PO.",
                }
            ),
        )
    )
    hold = Hold()
    fake_openai.reply(hold, ToolCall("GetConnectorStatus", {}))
    connect_google(rpc, browser, fake_google, "rep@acme.com")
    hold.wait_reached()
    try:
        item = next(
            json.loads(part["output"])["item"]
            for part in reversed(fake_openai.requests[-1]["input"])
            if part.get("type") == "function_call_output"
        )
        creates(
            fake_openai,
            {
                "name": "Extra PO check",
                "goal": "open_item:" + item["id"],
                "prompt": "Follow the customer PO.\nFinished when: The promised PO is verified.",
                "at": (clock() + timedelta(days=1))
                .replace(tzinfo=None)
                .isoformat(timespec="minutes"),
            },
        )
        fake_openai.reply("The document already keeps its useful future check.")
    finally:
        hold.release()
    deadline = time.monotonic() + HANG_GUARD
    while len(fake_openai.requests) < 4 or any(
        task["status"] in {"ready", "running"} for task in rpc.call("task.list")["tasks"]
    ):
        assert time.monotonic() < deadline
        time.sleep(0.02)
    assert rpc.call("routine.list")["routines"] == []
    output = next(
        json.loads(part["output"])
        for part in reversed(fake_openai.requests[-1]["input"])
        if part.get("type") == "function_call_output"
    )
    assert "error" in output and "Open items" in output["error"]
    assert rpc.call("execution.list")["cards"] == []


def test_a_related_provider_reply_can_resolve_an_expected_wait_before_its_due_check(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    fake_google.mailbox("rep@acme.com").add(
        Mail(
            "promised-agreement",
            sender="Customer <buyer@acme.com>",
            subject="Agreement tomorrow",
            text="I will send the signed and countersigned agreement tomorrow.",
            received=int(clock().timestamp() * 1000),
        )
    )
    fake_openai.reply(
        ToolCall(
            "UpdateOpenItems",
            file_call(
                {
                    "action": "add",
                    "goal_key": "promised-signature",
                    "text": "Await the signed agreement.",
                    "done_when": "Signed and countersigned agreement is verified.",
                    "next": "Read the promised agreement reply.",
                    "waiting_on": "them",
                    "check_at": clock().timestamp() + 86400,
                    "evidence": "The customer explicitly promised the signed agreement.",
                }
            ),
        )
    )
    fake_openai.reply("The expected reply is tracked privately.")
    account = connect_google(rpc, browser, fake_google, "rep@acme.com")
    deadline = time.monotonic() + HANG_GUARD
    while len(fake_openai.requests) < 2 or any(
        task["status"] in {"ready", "running"} for task in rpc.call("task.list")["tasks"]
    ):
        assert time.monotonic() < deadline
        time.sleep(0.02)
    item = next(
        json.loads(part["output"])["item"]
        for part in reversed(fake_openai.requests[-1]["input"])
        if part.get("type") == "function_call_output"
    )
    fake_openai.reply(
        ToolCall(
            "UpdateOpenItems",
            file_call(
                {
                    "action": "resolve",
                    "id": item["id"],
                    "expected_revision": 1,
                    "resolution": "fulfilled",
                    "evidence": "Actual customer reply confirms both signatures.",
                }
            ),
        )
    )
    fake_openai.reply("Verified completion is recorded privately.")
    fake_google.mailbox("rep@acme.com").add(
        Mail(
            "signed-agreement",
            sender="Customer <buyer@acme.com>",
            subject="Signed agreement",
            text="The signed and countersigned agreement is attached.",
            received=int(clock().timestamp() * 1000),
        )
    )
    gmail_tells_atlas(account, clock)
    deadline = time.monotonic() + HANG_GUARD
    while len(fake_openai.requests) < 4 or any(
        task["status"] in {"ready", "running"} for task in rpc.call("task.list")["tasks"]
    ):
        assert time.monotonic() < deadline
        time.sleep(0.02)
    result = next(
        json.loads(part["output"])["item"]
        for part in reversed(fake_openai.requests[-1]["input"])
        if part.get("type") == "function_call_output"
    )
    assert result["status"] == "fulfilled" and result["id"] == item["id"]
    before = len(fake_openai.requests)
    clock.now += timedelta(days=1)
    time.sleep(0.7)
    assert len(fake_openai.requests) == before
    assert rpc.call("routine.list")["routines"] == []
    assert rpc.call("execution.list")["cards"] == []
