"""Ambient Linear dispatch rereads current issues and preserves queued work and private outcomes."""

import json
import time
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas import paths
from atlas.proactive.event_messages import FRESH_READ
from tests.api.conftest import Waits
from tests.api.model_calls import deciding, received
from tests.api.open_item_writes import file_call
from tests.api.rpc import Rpc
from tests.api.test_linear_events import ROUTE, ambient, body, post
from tests.api.test_ws_linear import client as client
from tests.api.test_ws_linear import linear as linear
from tests.fakes.fake_openai import FakeOpenAI, Hold
from tests.waits import HANG_GUARD


def test_a_backlogged_issue_change_uses_current_context_when_atlas_starts(
    rpc: Rpc,
    browser: TestClient,
    fake_openai: FakeOpenAI,
    linear: Any,
) -> None:
    paths.config_file().write_text("execution:\n  active_tasks: 1\n")
    ambient(rpc, browser)
    hold = Hold()
    fake_openai.reply(hold, "First change assessed quietly.")
    assert post(browser, body(), delivery="first").status_code == 200
    hold.wait_reached()
    raw = json.loads(body())
    raw["webhookTimestamp"] += 1
    fake_openai.reply("Latest issue state assessed quietly.")
    try:
        assert post(browser, json.dumps(raw).encode(), delivery="second").status_code == 200
        deadline = time.monotonic() + HANG_GUARD
        while not received("linear.issue", 2):
            assert time.monotonic() < deadline
            time.sleep(0.02)
        linear.description = "The customer accepted the pilot; no handoff reminder remains."
    finally:
        hold.release()
    deadline = time.monotonic() + HANG_GUARD
    while len(fake_openai.requests) < 2:
        assert time.monotonic() < deadline
        time.sleep(0.02)
    assert "The customer accepted the pilot" in str(fake_openai.requests[-1]["input"])
    assert FRESH_READ in str(fake_openai.requests[-1]["input"])
    assert rpc.call("execution.list")["cards"] == []


@pytest.mark.parametrize("revoke", ["binding", "connection"])
@pytest.mark.parametrize("moment", ["queued", "backoff"])
def test_queued_ambient_events_do_not_investigate_a_revoked_source(
    rpc: Rpc,
    browser: TestClient,
    fake_openai: FakeOpenAI,
    revoke: str,
    linear: Any,
    waits: Waits,
    moment: str,
) -> None:
    paths.config_file().write_text("execution:\n  active_tasks: 1\n")
    ambient(rpc, browser)
    account = next(
        entry["connection_id"]
        for entry in rpc.call("source.list")["connections"]
        if entry["provider"] == "linear"
    )
    hold, retry = Hold(), Hold()
    fake_openai.reply(hold, "First event finished quietly.")
    assert post(browser, body(), delivery="first").status_code == 200
    hold.wait_reached()
    raw = json.loads(body())
    raw["webhookTimestamp"] += 1
    fake_openai.reply("Revoked events must not reach Atlas.")
    try:
        assert post(browser, json.dumps(raw).encode(), delivery="queued").status_code == 200
        deadline = time.monotonic() + HANG_GUARD
        while not received("linear.issue", 2):
            assert time.monotonic() < deadline
            time.sleep(0.02)
        if moment == "backoff":
            linear.read_busy = True
            waits.hold = retry
            hold.release()
            retry.wait_reached()
        if revoke == "binding":
            (paths.credentials_dir() / ("linear-event-" + ROUTE + ".json")).unlink()
        else:
            rpc.call("connection.remove", {"connection_id": account})
    finally:
        hold.release()
        retry.release()
    deadline = time.monotonic() + HANG_GUARD
    while deciding() or any(
        task["status"] in {"ready", "running"} for task in rpc.call("task.list")["tasks"]
    ):
        assert time.monotonic() < deadline
        time.sleep(0.02)
    assert len(fake_openai.requests) == 1
    assert rpc.call("execution.list")["cards"] == []


def test_paused_proactivity_retains_a_signed_event_for_resume(
    rpc: Rpc,
    browser: TestClient,
    fake_openai: FakeOpenAI,
) -> None:
    paths.config_file().write_text("proactivity:\n  enabled: false\n")
    ambient(rpc, browser)
    fake_openai.reply("The resumed change is assessed quietly.")
    assert post(browser, body()).status_code == 200
    time.sleep(1.3)
    assert fake_openai.requests == []
    paths.config_file().write_text("proactivity:\n  enabled: true\n")
    deadline = time.monotonic() + HANG_GUARD
    while not fake_openai.requests:
        assert time.monotonic() < deadline
        time.sleep(0.02)
    assert "Ship Friday" in str(fake_openai.requests[0]["input"])
    assert rpc.call("execution.list")["cards"] == []


@pytest.mark.parametrize("revoke", ["binding", "connection"])
def test_source_revocation_during_linear_backoff_prevents_a_provider_retry(
    rpc: Rpc,
    browser: TestClient,
    fake_openai: FakeOpenAI,
    linear: Any,
    waits: Waits,
    revoke: str,
) -> None:
    ambient(rpc, browser)
    identifier = rpc.call("connection.list")["connections"][0]["id"]
    pause = Hold()
    waits.hold = pause
    linear.read_busy = True
    assert post(browser, body()).status_code == 200
    pause.wait_reached()
    reads = sum(request.url.path == "/graphql" for request in linear.requests)
    try:
        if revoke == "binding":
            (paths.credentials_dir() / ("linear-event-" + ROUTE + ".json")).unlink()
        else:
            rpc.call("connection.remove", {"connection_id": identifier})
    finally:
        pause.release()
    time.sleep(1.2)
    assert sum(request.url.path == "/graphql" for request in linear.requests) == reads
    assert fake_openai.requests == []
    assert rpc.call("execution.list")["cards"] == []


def test_ambient_receipts_wait_for_queue_space_and_each_reach_atlas_once(
    rpc: Rpc,
    browser: TestClient,
    fake_openai: FakeOpenAI,
) -> None:
    paths.config_file().write_text("execution:\n  active_tasks: 1\n  queued_tasks: 1\n")
    ambient(rpc, browser)
    hold = Hold()
    fake_openai.reply(hold, "First event quiet.")
    assert post(browser, body(), delivery="first").status_code == 200
    hold.wait_reached()
    fake_openai.reply("Second event quiet.")
    fake_openai.reply("Third event quiet.")
    try:
        # Each on an issue of its own: changes on one issue share a waiting Wake-up.
        for number in (2, 3):
            raw = json.loads(body())
            raw["webhookTimestamp"] += number
            raw["data"]["id"] = raw["data"]["id"][:-1] + str(number)
            assert post(browser, json.dumps(raw).encode(), delivery=str(number)).status_code == 200
        deadline = time.monotonic() + HANG_GUARD
        while not any(source["pending"] > 0 for source in rpc.call("source.list")["connections"]):
            assert time.monotonic() < deadline
            time.sleep(0.02)
    finally:
        hold.release()
    deadline = time.monotonic() + HANG_GUARD
    while len(fake_openai.requests) < 3 or any(
        task["status"] in {"ready", "running"} for task in rpc.call("task.list")["tasks"]
    ):
        assert time.monotonic() < deadline
        time.sleep(0.02)
    assert len(fake_openai.requests) == 3
    assert all(FRESH_READ in str(request["input"]) for request in fake_openai.requests)
    assert rpc.call("execution.list")["cards"] == []


def test_a_changed_issue_advances_and_resolves_one_private_outcome(
    rpc: Rpc,
    browser: TestClient,
    fake_openai: FakeOpenAI,
    linear: Any,
) -> None:
    from tests.fakes.fake_openai import ToolCall

    ambient(rpc, browser)
    fake_openai.reply(
        ToolCall(
            "UpdateOpenItems",
            file_call(
                {
                    "action": "add",
                    "goal_key": "linear-pilot-outcome",
                    "text": "Follow the pilot until the customer accepts it.",
                    "done_when": "Customer pilot acceptance is verified.",
                    "next": "Read the current issue and relevant customer sources.",
                    "waiting_on": "them",
                    "check_at": time.time() + 86400,
                    "evidence": "Current Linear issue requests that the pilot ship Friday.",
                }
            ),
        )
    )
    fake_openai.reply("The unfinished pilot is tracked privately.")
    assert post(browser, body(), delivery="opened").status_code == 200
    deadline = time.monotonic() + HANG_GUARD
    while len(fake_openai.requests) < 2 or any(
        task["status"] in {"ready", "running"} for task in rpc.call("task.list")["tasks"]
    ):
        assert time.monotonic() < deadline
        time.sleep(0.02)
    output = next(
        json.loads(part["output"])
        for part in reversed(fake_openai.requests[-1]["input"])
        if part.get("type") == "function_call_output"
    )
    assert "item" in output, output
    item = output["item"]
    assert item["status"] == "open"
    linear.description = "Customer pilot acceptance is verified; the pilot is accepted."
    fake_openai.reply(
        ToolCall(
            "UpdateOpenItems",
            file_call(
                {
                    "action": "resolve",
                    "id": item["id"],
                    "expected_revision": item["revision"],
                    "resolution": "fulfilled",
                    "evidence": "Current issue confirms customer pilot acceptance.",
                }
            ),
        )
    )
    fake_openai.reply("The same outcome is resolved privately.")
    raw = json.loads(body())
    raw["webhookTimestamp"] += 1
    assert post(browser, json.dumps(raw).encode(), delivery="accepted").status_code == 200
    deadline = time.monotonic() + HANG_GUARD
    while len(fake_openai.requests) < 4 or any(
        task["status"] in {"ready", "running"} for task in rpc.call("task.list")["tasks"]
    ):
        assert time.monotonic() < deadline
        time.sleep(0.02)
    output = next(
        json.loads(part["output"])
        for part in reversed(fake_openai.requests[-1]["input"])
        if part.get("type") == "function_call_output"
    )
    assert output["item"]["id"] == item["id"]
    assert output["item"]["status"] == "fulfilled"
    assert rpc.call("execution.list")["cards"] == []
    assert rpc.call("session.list")["sessions"] == []


def test_pausing_after_admission_preserves_the_queued_change(
    rpc: Rpc,
    browser: TestClient,
    fake_openai: FakeOpenAI,
) -> None:
    paths.config_file().write_text("execution:\n  active_tasks: 1\n")
    ambient(rpc, browser)
    hold = Hold()
    fake_openai.reply(hold, "First change quiet.")
    assert post(browser, body(), delivery="first").status_code == 200
    hold.wait_reached()
    fake_openai.reply("Queued change assessed after resume.")
    try:
        raw = json.loads(body())
        raw["webhookTimestamp"] += 1
        assert post(browser, json.dumps(raw).encode(), delivery="queued").status_code == 200
        deadline = time.monotonic() + HANG_GUARD
        while not received("linear.issue", 2):
            assert time.monotonic() < deadline
            time.sleep(0.02)
        paths.config_file().write_text(
            "execution:\n  active_tasks: 1\nproactivity:\n  enabled: false\n"
        )
    finally:
        hold.release()
    time.sleep(1.3)
    assert len(fake_openai.requests) == 1
    # The second change is still held while proactivity is off.
    assert received("linear.issue", 2)
    paths.config_file().write_text("proactivity:\n  enabled: true\n")
    deadline = time.monotonic() + HANG_GUARD
    while len(fake_openai.requests) < 2:
        assert time.monotonic() < deadline
        time.sleep(0.02)
    assert rpc.call("execution.list")["cards"] == []
