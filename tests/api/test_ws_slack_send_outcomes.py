"""What becomes of an approved Slack card, as for an email card."""

from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.api.rpc import Rpc
from tests.api.slack_cards import (
    action_outcome,
    connect_esoteria,
    propose,
)
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.fake_slack import FakeSlack

type Json = dict[str, Any]

TO_DEALS = {"channel": "#deals", "text": "Acme signs Thursday."}


@pytest.fixture(autouse=True)
def esoteria(rpc: Rpc, browser: TestClient, fake_slack: FakeSlack) -> None:
    connect_esoteria(rpc, browser, fake_slack)


def _cut_off_and_unreadable(fake_slack: FakeSlack) -> None:
    fake_slack.drop("chat.postMessage")
    fake_slack.fail("conversations.history", "internal_error")


def test_uncertain_slack_post_pauses_without_posting_again(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_slack: FakeSlack
) -> None:
    _cut_off_and_unreadable(fake_slack)
    session, _ = propose(fake_openai, rpc, TO_DEALS)
    [task] = rpc.call("task.list", {"session_id": session})["tasks"]
    assert task["wait_reason"] == "reconciliation"
    assert task["steps"][0]["status"] == "uncertain"
    assert "check the conversation in Slack" in task["steps"][0]["summary"]
    assert rpc.call("task.continue", {"task_id": task["id"]})["accepted"] is False
    assert len(fake_slack.calls("chat.postMessage")) == 1


def test_an_uncertain_slack_post_notifies_that_it_needs_the_reps_answer(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_slack: FakeSlack
) -> None:
    _cut_off_and_unreadable(fake_slack)
    session, _ = propose(fake_openai, rpc, TO_DEALS)
    [task] = rpc.call("task.list", {"session_id": session})["tasks"]
    [notice] = rpc.call("notification.claim", {"device_id": "mac"})["notifications"]
    assert (notice["kind"], notice["session_id"]) == ("question", session)
    assert notice["heading"] == f"Did this go through: {task['steps'][0]['doing']}?"


@pytest.mark.parametrize(
    ("trouble", "problem"),
    [
        ("user_not_found", "Slack has nobody by that member id in this workspace."),
        ("no answer", "Slack didn't answer, so nothing was sent."),
    ],
)
def test_a_new_dm_slack_wont_open_after_approve_fails_and_posts_nothing(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_slack: FakeSlack, trouble: str, problem: str
) -> None:
    if trouble == "no answer":
        fake_slack.time_out("conversations.open")
    else:
        fake_slack.fail("conversations.open", trouble)

    _, _events = propose(fake_openai, rpc, {"people": ["Priya Rao"], "text": "Thursday works."})

    updates = [action_outcome(_events)]

    assert (updates[-1]["status"], updates[-1]["lifecycle"]["problem"]) == ("failed", problem)

    assert fake_slack.calls("chat.postMessage") == []


def test_a_post_whose_link_slack_wont_give_is_sent_with_the_link_made_as_slack_makes_them(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_slack: FakeSlack
) -> None:
    fake_slack.fail("chat.getPermalink", "internal_error")

    _, _events = propose(fake_openai, rpc, TO_DEALS)

    updates = [action_outcome(_events)]

    assert (updates[-1]["status"], updates[-1]["lifecycle"]["link"]) == (
        "sent",
        "https://esoteria.slack.com/archives/C0DEALS/p1791558000000001",
    )
    assert (updates[-1]["yes_word"], updates[-1]["outcome"]["word"]) == ("Send", "Sent")
