"""Actual event requests distinguish private tracking from useful delivered work."""

import time
from contextlib import closing
from typing import Any

from fastapi.testclient import TestClient

from atlas.store.db import connect
from tests.api.open_item_writes import file_call, to_the_minute
from tests.api.rpc import Rpc
from tests.api.test_linear_events import ambient, body, post
from tests.api.test_ws_linear import client as client
from tests.api.test_ws_linear import linear as linear
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, prompt_sent
from tests.waits import HANG_GUARD


def settled(rpc: Rpc, fake: FakeOpenAI, calls: int) -> None:
    deadline = time.monotonic() + HANG_GUARD
    while len(fake.requests) < calls or any(
        task["status"] in {"ready", "running"} for task in rpc.call("task.list")["tasks"]
    ):
        assert time.monotonic() < deadline
        time.sleep(0.02)


def result_contract(request: dict[str, Any]) -> str:
    return next(
        tool["description"] for tool in request["tools"] if tool["name"] == "PublishResultCard"
    )


def test_delivered_event_input_keeps_first_discovery_and_future_checks_private(
    rpc: Rpc,
    browser: TestClient,
    fake_openai: FakeOpenAI,
) -> None:
    ambient(rpc, browser)
    check_at = time.time() + 86400
    fake_openai.reply(
        ToolCall(
            "UpdateOpenItems",
            file_call(
                {
                    "action": "add",
                    "goal_key": "acceptance-private",
                    "text": "Await customer acceptance.",
                    "done_when": "Customer acceptance is verified.",
                    "next": "Check the customer's reply.",
                    "waiting_on": "them",
                    "check_at": check_at,
                    "evidence": "The quote requests confirmation tomorrow; no reply yet.",
                }
            ),
        )
    )
    fake_openai.reply("The pending acceptance and future check are tracked privately.")
    assert post(browser, body()).status_code == 200
    settled(rpc, fake_openai, 2)
    delivered = fake_openai.requests[-1]
    assert "alerts the user only when it needs them to decide or do something" in prompt_sent(
        delivered
    )
    for words in [prompt_sent(delivered), result_contract(delivered)]:
        assert "Creating or updating an Open item" in words
        assert "first discovery" in words and "future deadline" in words
        assert "ordinary private reply" in words
        assert "requested report or reminder" in words
        assert "meaningful development" in words and "blocker" in words
    with closing(connect()) as database:
        # No routine runs it (docs/adr/2026-11-15-a-due-next-check-starts-a-wake-up.md).
        assert database.execute(
            "SELECT waiting_on,check_at,status,monitoring FROM open_items "
            "WHERE text='Await customer acceptance.'"
        ).fetchone() == ("them", to_the_minute(check_at), "open", "active")
        assert (
            database.execute(
                "SELECT COUNT(*) FROM routines WHERE next_at=?", (to_the_minute(check_at),)
            ).fetchone()[0]
            == 0
        )
    assert rpc.call("execution.list")["cards"] == []
    assert rpc.call("session.list")["sessions"] == []
