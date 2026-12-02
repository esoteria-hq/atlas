"""The card tour's own-work script asks its question and carries the answer into its result."""

import time
from typing import Any

from fastapi.testclient import TestClient

from tests.api.rpc import Rpc
from tests.api.test_linear_events import ambient, body, post
from tests.api.test_verify_atlas_chats import card_tour
from tests.api.test_ws_linear import client as client
from tests.api.test_ws_linear import linear as linear
from tests.fakes.fake_openai import FakeOpenAI
from tests.waits import HANG_GUARD


def test_the_tour_own_question_has_an_item_and_resumes_to_its_result(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI, linear: Any
) -> None:
    ambient(rpc, browser)
    tour = card_tour(fake_openai)
    linear.description = tour.EVENTS["own-ask"]
    assert post(browser, body()).status_code == 200
    deadline = time.monotonic() + HANG_GUARD
    while True:
        cards = rpc.call("execution.list")["cards"]
        if cards and cards[0]["task"]["status"] in {"waiting", "completed", "failed"}:
            break
        assert time.monotonic() < deadline
        time.sleep(0.02)
    card = cards[0]
    assert card["task"]["status"] == "waiting"
    question = rpc.call("task.questions", {"task_id": card["id"]})
    assert question["questions"][0]["question"] == "When should the Acme pilot start?"

    assert rpc.call(
        "task.answer",
        {"task_id": card["id"], "question_id": question["question_id"], "text": "This month"},
    )["accepted"]
    deadline = time.monotonic() + HANG_GUARD
    while True:
        result = rpc.call("execution.get", {"task_id": card["id"]})["card"]
        if result["task"]["status"] in {"completed", "failed"}:
            break
        assert time.monotonic() < deadline
        time.sleep(0.02)
    assert result["task"]["status"] == "completed"
    assert result["title"] == "The Acme SSO plan is ready"
    assert result["answers"][0]["answer"] == "This month"
