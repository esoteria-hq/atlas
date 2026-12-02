"""A proactive communication owns one pending notice across helper questions and Devices."""

import time

import pytest
from fastapi.testclient import TestClient

from tests.api.open_item_cards import an_open_item
from tests.api.review_assertions import assert_prepared_reviews
from tests.api.rpc import Json, Rpc
from tests.api.test_linear_events import ambient, body, post
from tests.api.test_ws_linear import client as client
from tests.api.test_ws_linear import linear as linear
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall, prompt_sent
from tests.fakes.reviewer import hold_what_reaches_people
from tests.fakes.side_calls import is_side_call
from tests.waits import HANG_GUARD


@pytest.fixture(autouse=True)
def nobody_asked(fake_openai: FakeOpenAI) -> None:
    """Auto Review holds each invitation and comment here on its card, which these tests read
    (`test_ws_sends_now.py`: one the user asked for goes after review)."""
    hold_what_reaches_people(fake_openai)


def test_two_helper_questions_coalesce_to_one_pending_card_notice_across_devices(
    rpc: Rpc,
    browser: TestClient,
    fake_openai: FakeOpenAI,
) -> None:
    ambient(rpc, browser)

    def parent(request: Json) -> bool:
        return not is_side_call(request) and "Your assignment:" not in prompt_sent(request)

    reports = [Hold(), Hold()]
    subjects = ("term", "delivery date")
    for subject, report in zip(subjects, reports, strict=True):
        fake_openai.reply(
            ToolCall(
                "Task",
                {
                    "subagent_type": "executor",
                    "description": "Subagent",
                    "prompt": "Prepare the proposal's " + subject + ".",
                },
            ),
            when=parent,
        )
        fake_openai.reply(
            report,
            "Missing required choice: " + subject + ".",
            when=lambda request, subject=subject: (
                "Your assignment:" in prompt_sent(request)
                and "proposal's " + subject in prompt_sent(request)
            ),
        )
    fake_openai.reply("Helpers are preparing the proposal details.", when=parent)
    fake_openai.reply(
        ToolCall(
            "AskUserQuestion",
            {
                "open_item": an_open_item(),
                "questions": [
                    {
                        "question": "The proposal is prepared. Supply the missing " + subject + ".",
                        "options": ["Use the first option", "Use the second option"],
                    }
                    for subject in subjects
                ],
            },
        ),
        when=parent,
    )
    assert post(browser, body()).status_code == 200
    try:
        for report in reports:
            report.wait_reached()
    finally:
        for report in reports:
            report.release()
    deadline = time.monotonic() + HANG_GUARD
    while True:
        cards = rpc.call("execution.list")["cards"]
        if cards and cards[0]["needs_you"]:
            break
        assert time.monotonic() < deadline
        time.sleep(0.02)
    assert len(cards) == 1
    children = [task for task in rpc.call("task.list")["tasks"] if task["parent_id"]]
    assert len(children) == 2 and all(task["status"] == "completed" for task in children)
    assert not any(
        rpc.call("task.questions", {"task_id": child["id"]})["questions"] for child in children
    )
    assert len(rpc.call("task.questions", {"task_id": cards[0]["id"]})["questions"]) == 2
    notices = rpc.call("notification.claim", {"device_id": "mac"})["notifications"]
    assert len(notices) == 1, notices
    assert notices[0]["execution_id"] == cards[0]["id"]
    assert notices[0]["task_id"] == cards[0]["id"]
    assert rpc.call("notification.claim", {"device_id": "windows"})["notifications"] == []
    assert rpc.call("notification.ack", {"device_id": "mac", "ids": [notices[0]["id"]]})["accepted"]
    assert rpc.call("notification.claim", {"device_id": "mac"})["notifications"] == []
    assert rpc.call("session.list")["sessions"] == []


def test_a_new_question_version_after_an_answer_gets_a_new_card_alert(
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
                        "question": "Choose the proposal term.",
                        "options": ["One year", "Three years"],
                    }
                ],
            },
        )
    )
    assert post(browser, body()).status_code == 200
    deadline = time.monotonic() + HANG_GUARD
    while not (cards := rpc.call("execution.list")["cards"]) or not cards[0]["needs_you"]:
        assert time.monotonic() < deadline
        time.sleep(0.02)
    identifier = cards[0]["id"]
    first = rpc.call("task.questions", {"task_id": identifier})
    notices = rpc.call("notification.claim", {"device_id": "mac"})["notifications"]
    assert len(notices) == 1
    rpc.call("notification.ack", {"device_id": "mac", "ids": [notices[0]["id"]]})
    fake_openai.reply(
        ToolCall(
            "AskUserQuestion",
            {
                "open_item": an_open_item(),
                "questions": [
                    {
                        "question": "The term is set. Which delivery date should I quote?",
                        "options": ["Friday", "Monday"],
                    }
                ],
            },
        )
    )
    assert rpc.call(
        "task.answer",
        {"task_id": identifier, "question_id": first["question_id"], "text": "One year"},
    )["accepted"]
    deadline = time.monotonic() + HANG_GUARD
    while True:
        current = rpc.call("task.questions", {"task_id": identifier})
        if current["question_id"] and current["question_id"] != first["question_id"]:
            break
        assert time.monotonic() < deadline
        time.sleep(0.02)
    later = rpc.call("notification.claim", {"device_id": "windows"})["notifications"]
    assert len(later) == 1
    assert later[0]["id"] != notices[0]["id"]
    assert later[0]["execution_id"] == identifier


def test_useful_growth_card_keeps_supported_evidence_without_requiring_an_amount(
    rpc: Rpc,
    browser: TestClient,
    fake_openai: FakeOpenAI,
) -> None:
    ambient(rpc, browser)
    item = an_open_item()
    evidence = ["Customer requested a pilot proposal in issue ENG-42."]
    fake_openai.reply(
        ToolCall(
            "PublishResultCard",
            {
                "title": "Pilot proposal ready",
                "text": "The proposal is prepared for your review.",
                "category": "grow",
                "reason": "The proposal can open a supported customer opportunity.",
                "intent": "prepared_action",
                "evidence": evidence,
                "open_item": item,
            },
        )
    )
    assert post(browser, body()).status_code == 200
    deadline = time.monotonic() + HANG_GUARD
    while (
        not (cards := rpc.call("execution.list")["cards"])
        or cards[0]["task"]["status"] != "completed"
    ):
        assert time.monotonic() < deadline
        time.sleep(0.02)
    assert cards[0]["evidence"] == evidence
    assert cards[0]["category"] == "grow"
    assert "70,000" not in cards[0]["communication"]


def comment(account: str, words: str) -> ToolCall:
    return ToolCall(
        "CreateLinearComment",
        {
            "connection": account,
            "request_id": "comment-" + words.split()[0].lower(),
            "fields": {"issueId": "22222222-2222-4222-8222-222222222222", "body": words},
        },
    )


def reviewing(rpc: Rpc, owner: str | None = None) -> tuple[Json, Json]:
    """The card once its work waits on a pending review, and that review card."""
    deadline = time.monotonic() + HANG_GUARD
    while True:
        drafts = rpc.call("approval.list")["cards"]
        cards = [
            card
            for card in rpc.call("execution.list")["cards"]
            if owner in {None, card["id"]} and card["needs_you"] and card.get("reviews")
        ]
        if drafts and cards:
            return cards[0], drafts[0]
        assert time.monotonic() < deadline, (drafts, rpc.call("task.list"))
        time.sleep(0.02)


def test_a_hidden_event_card_reaching_review_surfaces_and_notifies_once(
    rpc: Rpc,
    browser: TestClient,
    fake_openai: FakeOpenAI,
) -> None:
    ambient(rpc, browser)
    account = rpc.call("connection.list")["connections"][-1]["id"]
    fake_openai.reply(comment(account, "Confirming Friday for the pilot."))
    fake_openai.reply("The pilot comment waits for your review.")
    assert post(browser, body()).status_code == 200
    card, draft = reviewing(rpc)
    assert card["origin"]["kind"] == "event"
    assert_prepared_reviews(card["reviews"], [draft])
    assert_prepared_reviews(
        rpc.call("execution.get", {"task_id": card["id"]})["card"]["reviews"], [draft]
    )
    notices = rpc.call("notification.claim", {"device_id": "mac"})["notifications"]
    assert [(n["task_id"], n["execution_id"], n["kind"], n["heading"]) for n in notices] == [
        (card["id"], card["id"], "approval", draft["heading"])
    ]
    assert draft["heading"]
    assert rpc.call("notification.claim", {"device_id": "windows"})["notifications"] == []
    assert rpc.call("notification.ack", {"device_id": "mac", "ids": [notices[0]["id"]]})["accepted"]
    assert rpc.call("notification.claim", {"device_id": "mac"})["notifications"] == []


def test_an_unchanged_event_check_stays_off_the_cards_without_a_notice(
    rpc: Rpc,
    browser: TestClient,
    fake_openai: FakeOpenAI,
) -> None:
    ambient(rpc, browser)
    fake_openai.reply("Nothing changed for the rep.")
    assert post(browser, body()).status_code == 200
    deadline = time.monotonic() + HANG_GUARD
    while not any(task["status"] == "completed" for task in rpc.call("task.list")["tasks"]):
        assert time.monotonic() < deadline
        time.sleep(0.02)
    assert rpc.call("execution.list")["cards"] == []
    assert rpc.call("approval.list")["cards"] == []
    assert rpc.call("notification.claim", {"device_id": "mac"})["notifications"] == []


def test_viewing_the_owning_card_acknowledges_its_review_notice(
    rpc: Rpc,
    browser: TestClient,
    fake_openai: FakeOpenAI,
) -> None:
    ambient(rpc, browser)
    account = rpc.call("connection.list")["connections"][-1]["id"]
    fake_openai.reply(comment(account, "Confirming Friday for the pilot."))
    fake_openai.reply("The pilot comment waits for your review.")
    assert post(browser, body()).status_code == 200
    card, _ = reviewing(rpc)
    viewed = rpc.call(
        "notification.claim", {"device_id": "mac", "viewing_execution_id": card["id"]}
    )
    assert viewed["notifications"] == []
    assert rpc.call("notification.claim", {"device_id": "windows"})["notifications"] == []


def test_a_follow_ups_review_belongs_to_and_notifies_its_owning_card(
    rpc: Rpc,
    browser: TestClient,
    fake_openai: FakeOpenAI,
) -> None:
    ambient(rpc, browser)
    account = rpc.call("connection.list")["connections"][-1]["id"]
    fake_openai.reply(
        ToolCall(
            "PublishResultCard",
            {
                "title": "Pilot confirmed for Friday",
                "text": "The pilot is confirmed for Friday.",
                "category": "answer",
                "reason": "The rep tracks the pilot date.",
                "open_item": an_open_item(),
            },
        )
    )
    assert post(browser, body()).status_code == 200
    deadline = time.monotonic() + HANG_GUARD
    while (
        not (cards := rpc.call("execution.list")["cards"])
        or cards[0]["task"]["status"] != "completed"
    ):
        assert time.monotonic() < deadline
        time.sleep(0.02)
    identifier = cards[0]["id"]
    for notice in rpc.call("notification.claim", {"device_id": "mac"})["notifications"]:
        rpc.call("notification.ack", {"device_id": "mac", "ids": [notice["id"]]})
    fake_openai.reply(comment(account, "Thanks, Friday works."))
    fake_openai.reply("The reply waits for your review.")
    followup = rpc.call("execution.ask", {"task_id": identifier, "text": "Reply on the issue."})
    card, draft = reviewing(rpc, identifier)
    assert_prepared_reviews(card["reviews"], [draft])
    assert draft["session_id"] == followup["session_id"]
    notices = rpc.call("notification.claim", {"device_id": "mac"})["notifications"]
    assert [(n["task_id"], n["execution_id"]) for n in notices] == [(identifier, identifier)]
