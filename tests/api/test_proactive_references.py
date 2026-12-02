"""A proactive card shows the action cards and links the files its own work prepared, and nothing
else."""

import hashlib
import json
import time
from contextlib import closing
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.api.google_accounts import connect_google
from tests.api.open_item_cards import an_open_item
from tests.api.rpc import Rpc
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall
from tests.waits import HANG_GUARD


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"observe_sources": True}


def _publish(task_id: str, session_id: str, name: str) -> str:
    from atlas.store import published_files
    from atlas.store.db import connect

    content = ("Prepared " + name).encode()
    with closing(connect()) as database:
        return published_files.publish(
            database,
            task_id=task_id,
            session_id=session_id,
            name=name,
            content=content,
            digest=hashlib.sha256(content).hexdigest(),
            now=time.time(),
        ).id


def task_status(rpc: Rpc, task_id: str) -> str:
    return next(t["status"] for t in rpc.call("task.list")["tasks"] if t["id"] == task_id)


def financial_assessments_ended(rpc: Rpc) -> None:
    """Wait out the cards' financial assessments: each starts on its own once its card's
    preparation ends, and one ending between two reads of a card changes it."""
    deadline = time.monotonic() + HANG_GUARD
    while any(
        card["financial"] and card["financial"]["status"] in {"pending", "researching"}
        for card in rpc.call("approval.list")["cards"]
    ):
        assert time.monotonic() < deadline
        time.sleep(0.02)


def test_a_card_shows_its_own_draft_and_links_its_own_file_but_not_anothers(
    rpc: Rpc,
    browser: TestClient,
    fake_openai: FakeOpenAI,
    fake_google: FakeGoogle,
) -> None:
    mailbox = "rep@acme.com"
    fake_openai.reply(
        ToolCall(
            "email_send",
            {
                "account": mailbox,
                "to": ["priya@acme.com"],
                "subject": "Pricing",
                "body": "Here is the pricing we discussed.",
            },
            call_id="send",
        )
    )
    result: dict[str, object] = {
        "title": "Pricing follow-up drafted",
        "text": "The pricing follow-up and its one-pager wait for your review.",
        "category": "grow",
        "reason": "Following up on pricing advances the open opportunity.",
        "intent": "prepared_action",
        "open_item": an_open_item(),
    }
    foreign, owned = dict(result), dict(result)
    hold = Hold()
    fake_openai.reply(hold, ToolCall("PublishResultCard", foreign))
    fake_openai.reply(ToolCall("PublishResultCard", owned))
    connect_google(rpc, browser, fake_google, mailbox)
    hold.wait_reached()
    [draft] = rpc.call("approval.list")["cards"]
    [task] = [t for t in rpc.call("task.list")["tasks"] if t["status"] == "running"]
    mine = _publish(task["id"], task["session_id"], "pricing.md")
    theirs = _publish("another-task", "another-session", "elsewhere.md")
    foreign.update(prepared_files=[theirs])
    owned.update(prepared_files=[mine])
    hold.release()
    deadline = time.monotonic() + HANG_GUARD
    while len(fake_openai.requests) < 3 or task_status(rpc, task["id"]) == "running":
        assert time.monotonic() < deadline
        time.sleep(0.02)
    financial_assessments_ended(rpc)
    outputs = [
        json.loads(part["output"])
        for part in fake_openai.requests[-1]["input"]
        if part.get("type") == "function_call_output"
    ]
    assert "error" in outputs[-1]
    card = rpc.call("execution.get", {"task_id": task["id"]})["card"]
    assert card["reviews"] == rpc.call("approval.list")["cards"]
    assert [review["id"] for review in card["reviews"]] == [draft["id"]]
    # Once Atlas chose the work's Grow, Save or Answer, the work's cards carry it.
    assert (draft["category"], card["reviews"][0]["category"]) == ("answer", "grow")
    assert card["prepared_files"] == [mine]
    assert [file["id"] for file in card["files"]] == [mine]
    assert rpc.call("approval.list")["cards"][0]["status"] == "pending"
    assert fake_google.sent(mailbox) == []
