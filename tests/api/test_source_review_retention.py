"""Pruning temporary event receipts preserves freshness checks on owning-card continuations."""

import time
from contextlib import closing

import pytest
from fastapi.testclient import TestClient

from atlas.store import db, observations
from tests.api.rpc import Rpc, RpcError
from tests.api.test_linear_events import ambient, body, post
from tests.api.test_proactive_card_recovery import finished
from tests.api.test_proactive_notifications import comment, reviewing
from tests.api.test_source_review_fence import client as client
from tests.api.test_source_review_fence import pilot_result
from tests.api.test_source_review_fence import read_holds as read_holds
from tests.api.test_ws_linear import Linear
from tests.api.test_ws_linear import linear as linear
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.waits import HANG_GUARD


@pytest.mark.parametrize("prune_cancellation", [False, True])
def test_expired_receipts_keep_source_fence_on_waiting_owner_followup(
    rpc: Rpc,
    browser: TestClient,
    linear: Linear,
    fake_openai: FakeOpenAI,
    prune_cancellation: bool,
) -> None:
    ambient(rpc, browser)
    account = rpc.call("connection.list")["connections"][-1]["id"]
    fake_openai.reply(pilot_result())
    assert post(browser, body()).status_code == 200
    deadline = time.monotonic() + HANG_GUARD
    while not (cards := rpc.call("execution.list")["cards"]):
        assert time.monotonic() < deadline
        time.sleep(0.02)
    owner = finished(rpc, cards[0]["id"])
    fake_openai.reply(
        ToolCall(
            "AskUserQuestion",
            {
                "questions": [
                    {"question": "Which date should I confirm?", "options": ["Friday", "Monday"]}
                ]
            },
        )
    )
    followup = rpc.call(
        "execution.ask", {"task_id": owner["id"], "text": "Confirm the pilot date on the issue."}
    )
    deadline = time.monotonic() + HANG_GUARD
    while not (question := rpc.call("task.questions", {"task_id": followup["task_id"]}))[
        "questions"
    ]:
        assert time.monotonic() < deadline
        time.sleep(0.02)
    with closing(db.connect()) as database:
        observations.forget_context(database, time.time() + 91 * 86400)
        assert (
            database.execute(
                "SELECT 1 FROM proactive_observations WHERE task_id=?", (owner["id"],)
            ).fetchone()
            is None
        )
    fake_openai.reply(pilot_result())
    linear.description = "The pilot was cancelled. Do not confirm Friday."
    assert post(browser, body(when=time.time() + 0.1), delivery="cancelled").status_code == 200
    deadline = time.monotonic() + HANG_GUARD
    while not (
        cards := [card for card in rpc.call("execution.list")["cards"] if card["id"] != owner["id"]]
    ):
        assert time.monotonic() < deadline
        time.sleep(0.02)
    finished(rpc, cards[0]["id"])
    if prune_cancellation:
        with closing(db.connect()) as database:
            observations.forget_context(database, time.time() + 91 * 86400)
            assert database.execute("SELECT 1 FROM proactive_observations").fetchone() is None
    fake_openai.reply(comment(account, "Confirming Friday for the pilot."))
    fake_openai.reply("The confirmation waits for review.")
    assert rpc.call(
        "task.answer",
        {"task_id": followup["task_id"], "question_id": question["question_id"], "text": "Friday"},
    )["accepted"]
    _owner, draft = reviewing(rpc, owner["id"])
    with pytest.raises(RpcError, match="changed|fresh|source"):
        rpc.call("approval.decide", {"approval_id": draft["id"], "decision": "approve"})
    assert not any(b"commentCreate" in request.content for request in linear.requests)
