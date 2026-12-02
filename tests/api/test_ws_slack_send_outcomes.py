"""What becomes of an approved Slack card, as for an email card: Failed with Slack's reason in plain
words (opening a new DM included), Couldn't confirm when the post was cut off (never posted
again), failed when its workspace was disconnected, once however many times or places it is
approved, and the outcome told to the model with the session's next message."""

from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas.tools.step_words import shown_summary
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


@pytest.mark.parametrize(
    ("error", "problem"),
    [
        ("not_in_channel", "The rep isn't in that Slack channel, so Atlas can't post in it."),
        ("is_archived", "That Slack channel is archived."),
        ("msg_too_long", "The message is too long for Slack."),
        ("restricted_action", "This Slack workspace's admin doesn't allow that."),
        (
            "restricted_action_read_only_channel",
            "Only some people may post in that Slack channel, and the rep isn't one of them.",
        ),
        (
            "restricted_action_thread_only_channel",
            "That Slack channel takes replies in threads only.",
        ),
        (
            "channel_not_found",
            "Slack has no such channel, or it is private and the rep isn't in it.",
        ),
    ],
)
def test_a_post_slack_refuses_fails_with_the_reason_in_plain_words(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_slack: FakeSlack, error: str, problem: str
) -> None:
    fake_slack.fail("chat.postMessage", error)

    _, _events = propose(fake_openai, rpc, TO_DEALS)

    updates = [action_outcome(_events)]

    # The card says Slack's reason to the rep ("You aren't in that channel").
    assert (updates[-1]["status"], updates[-1]["problem"], updates[-1]["link"]) == (
        "failed",
        shown_summary(problem),
        None,
    )


def _cut_off_and_unreadable(fake_slack: FakeSlack) -> None:
    """The post is cut off, and Slack can't then say whether it went: a dropped post Atlas finds
    by its words shows sent (`tests/api/test_checked_slack_sends.py`)."""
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

    assert (updates[-1]["status"], updates[-1]["problem"]) == ("failed", problem)

    assert fake_slack.calls("chat.postMessage") == []


def test_a_post_whose_link_slack_wont_give_is_sent_with_the_link_made_as_slack_makes_them(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_slack: FakeSlack
) -> None:
    fake_slack.fail("chat.getPermalink", "internal_error")

    _, _events = propose(fake_openai, rpc, TO_DEALS)

    updates = [action_outcome(_events)]

    assert (updates[-1]["status"], updates[-1]["link"]) == (
        "sent",
        "https://esoteria.slack.com/archives/C0DEALS/p1791558000000001",
    )
    # A channel post's key said Send: the user sees it Sent, the engine's yes word gone through.
    assert (updates[-1]["yes_word"], updates[-1]["outcome"]["word"]) == ("Send", "Sent")
