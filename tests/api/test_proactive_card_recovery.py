"""Proactive card questions and owned inputs survive restart and scoped helper waits."""

import json
import time
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from atlas.api.app import create_app
from atlas.integrations.linear import linear_app
from atlas.integrations.providers import Provider, Providers
from tests.api.model_calls import received
from tests.api.open_item_cards import an_open_item
from tests.api.rep_client import rep_client
from tests.api.review_assertions import assert_prepared_reviews
from tests.api.rpc import Json, Rpc, RpcError
from tests.api.test_linear_events import ambient, body, post, upload_pricing
from tests.api.test_ws_linear import client as client
from tests.api.test_ws_linear import linear as linear
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall, prompt_sent
from tests.fakes.reviewer import hold_what_reaches_people
from tests.fakes.side_calls import is_coordinator_call
from tests.waits import HANG_GUARD


@pytest.fixture(autouse=True)
def nobody_asked(fake_openai: FakeOpenAI) -> None:
    """Auto Review holds each invitation and comment here on its card, which these tests read
    (`test_ws_sends_now.py`: one the user asked for goes after review)."""
    hold_what_reaches_people(fake_openai)


def waiting_card(rpc: Rpc) -> dict[str, Any]:
    deadline = time.monotonic() + HANG_GUARD
    while True:
        cards = rpc.call("execution.list")["cards"]
        if cards and cards[0]["needs_you"]:
            return cards[0]
        assert time.monotonic() < deadline, json.dumps(rpc.call("task.list"))
        time.sleep(0.02)


def finished(rpc: Rpc, identifier: str) -> dict[str, Any]:
    deadline = time.monotonic() + HANG_GUARD
    while True:
        card = rpc.call("execution.get", {"task_id": identifier})["card"]
        if card["task"]["status"] == "completed":
            return card
        assert time.monotonic() < deadline
        time.sleep(0.02)


def application(fake_openai: FakeOpenAI, linear: Any):
    return create_app(
        openai=fake_openai.client(),
        providers=Providers(
            Provider(
                linear_app("client", "secret"),
                httpx.AsyncClient(transport=httpx.MockTransport(linear.answer)),
            )
        ),
        learn_your_voice=False,
    )


def recovered_question_files(
    rpc: Rpc, task_id: str, question: dict[str, Any], with_file: bool
) -> list[str]:
    recovered = rpc.call("task.questions", {"task_id": task_id})
    assert recovered["question_id"] == question["question_id"]
    assert recovered["questions"] == question["questions"]
    assert [file["name"] for file in recovered["files"]] == (["pricing.txt"] if with_file else [])
    return [file["id"] for file in recovered["files"]]


@pytest.mark.parametrize("with_file", [False, True])
def test_a_card_resumes_its_exact_question_and_owned_input_after_restart(
    fake_openai: FakeOpenAI,
    linear: Any,
    with_file: bool,
) -> None:
    fake_openai.reply(
        ToolCall(
            "AskUserQuestion",
            {
                "open_item": an_open_item(),
                "questions": [
                    {
                        "question": "The proposal draft is prepared. "
                        "Supply the price to complete it.",
                        "options": ["Use USD 100", "Upload pricing"],
                    }
                ],
            },
        )
    )
    with (
        rep_client(application(fake_openai, linear)) as browser,
        browser.websocket_connect("/ws") as socket,
    ):
        rpc = Rpc(socket)
        ambient(rpc, browser)
        item = an_open_item()
        assert post(browser, body()).status_code == 200
        card = waiting_card(rpc)
        question = rpc.call("task.questions", {"task_id": card["id"]})
        files = []
        if with_file:
            partial = rpc.call(
                "message_file.start",
                {
                    "session_id": card["task"]["session_id"],
                    "task_id": card["id"],
                    "question_id": question["question_id"],
                    "name": "incomplete.txt",
                    "media_type": "text/plain",
                    "size": 10,
                },
            )
            with pytest.raises(RpcError):
                rpc.call(
                    "task.answer",
                    {
                        "task_id": card["id"],
                        "question_id": question["question_id"],
                        "text": "Use this file",
                        "file_ids": [partial["file_id"]],
                    },
                )
            upload = upload_pricing(
                rpc, card["task"], question, b"Supplied price: USD 100 per seat."
            )
            files = [upload["file_id"]]
    with (
        rep_client(application(fake_openai, linear)) as browser,
        browser.websocket_connect("/ws") as socket,
    ):
        rpc = Rpc(socket)
        resumed = rpc.call("execution.get", {"task_id": card["id"]})["card"]
        assert resumed["task"]["status"] == "waiting"
        files = recovered_question_files(rpc, card["id"], question, with_file)
        assert not rpc.call(
            "task.answer",
            {"task_id": card["id"], "question_id": "stale", "text": "USD 50", "file_ids": files},
        )["accepted"]
        if with_file:
            fake_openai.reply(ToolCall("ReadMessageFile", {"file_id": files[0]}))
        fake_openai.reply(
            ToolCall(
                "PublishResultCard",
                {
                    "title": "Proposal ready",
                    "text": "The proposal uses USD 100 per seat and is ready to review.",
                    "category": "grow",
                    "reason": "A supported customer proposal can advance the opportunity.",
                    "open_item": item,
                },
            )
        )
        assert rpc.call(
            "task.answer",
            {
                "task_id": card["id"],
                "question_id": question["question_id"],
                "text": "Use USD 100 per seat.",
                "file_ids": files,
            },
        )["accepted"]
        result = finished(rpc, card["id"])
        assert len(rpc.call("execution.list")["cards"]) == 1
        assert len(result["answers"]) == 1
        assert result["answers"][0]["question_id"] == question["question_id"]
        if with_file:
            assert result["answers"][0]["files"][0]["name"] == "pricing.txt"
            assert "Supplied price: USD 100 per seat." in str(fake_openai.requests[-1]["input"])
        assert rpc.call("session.list")["sessions"] == []


def test_a_scoped_helper_reports_its_question_for_the_parent_card(
    rpc: Rpc,
    browser: TestClient,
    fake_openai: FakeOpenAI,
) -> None:
    ambient(rpc, browser)
    item = an_open_item()
    child_report = Hold()

    def parent(request: Json) -> bool:
        # The Coordinator's run, which decides the change first, is no parent.
        return "Your assignment:" not in prompt_sent(request) and not is_coordinator_call(request)

    fake_openai.reply(
        ToolCall(
            "Task",
            {
                "subagent_type": "executor",
                "description": "Subagent",
                "prompt": "Prepare the customer proposal.",
            },
        ),
        when=parent,
    )
    fake_openai.reply("A helper is preparing the proposal.", when=parent)
    fake_openai.reply(
        child_report,
        "Missing required choice: should the proposal use one year or three years?",
        when=lambda request: "Your assignment:" in prompt_sent(request),
    )
    fake_openai.reply(
        ToolCall(
            "AskUserQuestion",
            {
                "open_item": an_open_item(),
                "questions": [
                    {
                        "question": "Customer context is read. "
                        "Which term should the prepared proposal use?",
                        "options": ["One year", "Three years"],
                    }
                ],
            },
        ),
        when=parent,
    )
    assert post(browser, body()).status_code == 200
    child_report.wait_reached()
    child_report.release()
    card = waiting_card(rpc)
    members = rpc.call("task.list", {"task_id": card["id"]})["tasks"]
    child = next(task for task in members if task["parent_id"] == card["id"])
    assert child["status"] == "completed"
    assert not rpc.call("task.questions", {"task_id": child["id"]})["questions"]
    child_request = next(
        request for request in fake_openai.requests if "Your assignment:" in prompt_sent(request)
    )
    assert "AskUserQuestion" not in {tool["name"] for tool in child_request.get("tools", [])}
    question = rpc.call("task.questions", {"task_id": card["id"]})
    fake_openai.reply(
        ToolCall(
            "PublishResultCard",
            {
                "title": "Proposal prepared",
                "text": "The one-year proposal is ready to review.",
                "category": "grow",
                "reason": "Prepared work advances the supported customer opportunity.",
                "open_item": item,
            },
        )
    )
    assert rpc.call(
        "task.answer",
        {"task_id": card["id"], "question_id": question["question_id"], "text": "One year"},
    )["accepted"]
    result = finished(rpc, card["id"])
    assert result["answers"][0]["task_id"] == card["id"]
    assert "Missing required choice" not in result["communication"]
    assert len(rpc.call("execution.list")["cards"]) == 1
    assert rpc.call("session.list")["sessions"] == []


def test_try_again_on_a_source_repair_rereads_access_before_resuming_the_same_card(
    rpc: Rpc,
    browser: TestClient,
    fake_openai: FakeOpenAI,
    linear: Any,
) -> None:
    from atlas import paths
    from tests.fakes.fake_openai import Hold

    paths.config_file().write_text("execution:\n  active_tasks: 1\n")
    ambient(rpc, browser)
    item = an_open_item()
    hold = Hold()
    fake_openai.reply(hold, "First change quietly assessed.")
    assert post(browser, body(), delivery="first").status_code == 200
    hold.wait_reached()
    try:
        raw = json.loads(body())
        raw["webhookTimestamp"] += 1
        assert post(browser, json.dumps(raw).encode(), delivery="queued").status_code == 200
        # The second change is held, its Wake-up queued behind the first.
        deadline = time.monotonic() + HANG_GUARD
        while not received("linear.issue", 2):
            assert time.monotonic() < deadline
            time.sleep(0.02)
        linear.denied = True
    finally:
        hold.release()
    card = waiting_card(rpc)
    assert "cannot be read" in card["stuck_reason"]
    assert card["stuck_fix"] == "try_again"
    before = card["task"]["updated_at"]
    assert rpc.call("task.continue", {"task_id": card["id"]})["accepted"]
    deadline = time.monotonic() + HANG_GUARD
    while True:
        current = rpc.call("execution.get", {"task_id": card["id"]})["card"]
        if current["task"]["updated_at"] > before and current["stuck_reason"]:
            break
        assert time.monotonic() < deadline
        time.sleep(0.02)
    # Still denied: Try again read the access again before any model ran, and it is stuck again.
    assert "cannot be read" in current["stuck_reason"]
    assert len(fake_openai.requests) == 1
    linear.denied = False
    fake_openai.reply(
        ToolCall(
            "PublishResultCard",
            {
                "title": "Issue review ready",
                "text": "Current issue access is restored; the review is ready.",
                "category": "answer",
                "reason": "Restored access enabled the useful requested review.",
                "open_item": item,
            },
        )
    )
    assert rpc.call("task.continue", {"task_id": card["id"]})["accepted"]
    result = finished(rpc, card["id"])
    assert "restored" in result["communication"]
    assert len(rpc.call("execution.list")["cards"]) == 1


def test_a_file_removed_from_a_card_question_stays_out_of_its_answer(
    rpc: Rpc,
    browser: TestClient,
    fake_openai: FakeOpenAI,
) -> None:
    ambient(rpc, browser)
    fake_openai.reply(
        ToolCall(
            "AskUserQuestion",
            {
                "open_item": an_open_item(),
                "questions": [
                    {
                        "question": "The proposal draft is prepared. "
                        "Supply the price to complete it.",
                        "options": ["Use USD 100", "Upload pricing"],
                    }
                ],
            },
        )
    )
    assert post(browser, body()).status_code == 200
    card = waiting_card(rpc)
    question = rpc.call("task.questions", {"task_id": card["id"]})
    wrong = upload_pricing(rpc, card["task"], question, b"Old price: USD 90 per seat.")
    kept = upload_pricing(rpc, card["task"], question, b"Supplied price: USD 100 per seat.")
    removal = {
        "task_id": card["id"],
        "question_id": question["question_id"],
        "file_id": wrong["file_id"],
    }
    with pytest.raises(RpcError):
        rpc.call("message_file.remove", {**removal, "question_id": "stale"})
    assert rpc.call("message_file.remove", removal) == {"removed": True}
    assert rpc.call("message_file.remove", removal) == {"removed": False}
    listed = rpc.call("task.questions", {"task_id": card["id"]})["files"]
    assert [file["id"] for file in listed] == [kept["file_id"]]
    with pytest.raises(RpcError):
        rpc.call(
            "task.answer",
            {
                "task_id": card["id"],
                "question_id": question["question_id"],
                "text": "Use these files",
                "file_ids": [wrong["file_id"]],
            },
        )


def _comments(linear: Any) -> list[Any]:
    return [
        request
        for request in linear.requests
        if request.url.path == "/graphql"
        and "commentCreate" in json.loads(request.content)["query"]
    ]


def test_one_card_goes_from_question_to_review_to_completion_across_a_restart(
    fake_openai: FakeOpenAI,
    linear: Any,
) -> None:
    fake_openai.reply(
        ToolCall(
            "AskUserQuestion",
            {
                "open_item": an_open_item(),
                "questions": [
                    {
                        "question": "The pilot thread is read. Which day should I confirm?",
                        "options": ["Friday", "Monday"],
                    }
                ],
            },
        )
    )
    with (
        rep_client(application(fake_openai, linear)) as browser,
        browser.websocket_connect("/ws") as socket,
    ):
        rpc = Rpc(socket)
        ambient(rpc, browser)
        account = rpc.call("connection.list")["connections"][-1]["id"]
        assert post(browser, body()).status_code == 200
        card = waiting_card(rpc)
        question = rpc.call("task.questions", {"task_id": card["id"]})
        fake_openai.reply(
            ToolCall(
                "CreateLinearComment",
                {
                    "connection": account,
                    "request_id": "confirm-friday",
                    "fields": {
                        "issueId": "22222222-2222-4222-8222-222222222222",
                        "body": "Confirming Friday for the pilot.",
                    },
                },
            )
        )
        fake_openai.reply("The confirmation waits for your review.")
        assert rpc.call(
            "task.answer",
            {"task_id": card["id"], "question_id": question["question_id"], "text": "Friday"},
        )["accepted"]
        deadline = time.monotonic() + HANG_GUARD
        while not (drafts := rpc.call("approval.list")["cards"]) or (
            rpc.call("execution.get", {"task_id": card["id"]})["card"]["task"]["wait_reason"]
            != "approval"
        ):
            assert time.monotonic() < deadline
            time.sleep(0.02)
        [draft] = drafts
    assert _comments(linear) == []
    with (
        rep_client(application(fake_openai, linear)) as browser,
        browser.websocket_connect("/ws") as socket,
    ):
        rpc = Rpc(socket)
        [resumed] = rpc.call("execution.list")["cards"]
        assert resumed["id"] == card["id"] and resumed["needs_you"]
        assert_prepared_reviews(resumed["reviews"], [draft])
        assert_prepared_reviews(rpc.call("approval.list")["cards"], [draft])
        assert not rpc.call(
            "task.answer",
            {"task_id": card["id"], "question_id": question["question_id"], "text": "Monday"},
        )["accepted"]
        fake_openai.reply("Confirmed Friday on the issue.")
        rpc.call("approval.decide", {"approval_id": draft["id"], "decision": "approve"})
        with pytest.raises(RpcError):
            rpc.call("approval.decide", {"approval_id": draft["id"], "decision": "approve"})
        result = finished(rpc, card["id"])
        assert result["id"] == card["id"]
        assert [review["status"] for review in result["reviews"]] == ["sent"]
        assert [answer["question_id"] for answer in result["answers"]] == [question["question_id"]]
        assert len(rpc.call("execution.list")["cards"]) == 1
    assert len(_comments(linear)) == 1
