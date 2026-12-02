"""An approved Slack message is a checked send: it goes out as its words alone, and when Atlas
can't tell whether it went it looks in the conversation around the try for the user's own
message saying those words, as Slack gives them back, asking the user only when Slack can't say;
and a Try again never posts twice (`atlas/approvals/checked_sends.py`)."""

import json
import time
from collections.abc import Callable
from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas.store.approvals import Card, find_card
from atlas.store.db import connect
from tests.api.rpc import Rpc
from tests.api.slack_cards import ASKED, ASKED_LINK, ESOTERIA, connect_esoteria
from tests.api.test_ws_approvals import card_of, decide, updates_until_settled
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.fake_slack import FakeSlack
from tests.fakes.slack_content import SlackFile, SlackPost
from tests.waits import HANG_GUARD

type Json = dict[str, Any]

# Slack gives these words back escaped and with the address linked:
# `Acme &amp; Co sign Thursday: <https://acme.com/deal>`.
WORDS = "Acme & Co sign Thursday: https://acme.com/deal"
AS_SLACK_KEEPS_THEM = "Acme &amp; Co sign Thursday: <https://acme.com/deal>"
TO_DEALS = {"channel": "#deals", "text": WORDS}
FOUND = "Atlas checked: Atlas found the message in Slack."
NOT_THERE = "Atlas looked in Slack and the message isn't there, so it didn't go."
UNKNOWN_SLACK = "Atlas can't tell whether it went: check the conversation in Slack."


@pytest.fixture(autouse=True)
def esoteria(rpc: Rpc, browser: TestClient, fake_slack: FakeSlack) -> None:
    connect_esoteria(rpc, browser, fake_slack)


def _proposed(rpc: Rpc, fake_openai: FakeOpenAI, arguments: Json) -> tuple[str, Json]:
    """A Slack card the model proposed: its session and the card."""
    fake_openai.reply(ToolCall("slack_send", arguments, call_id="call-1"))
    fake_openai.reply("Ready for your yes.")
    session = rpc.call("session.create")["session_id"]
    events = rpc.submit(session, "Send this Slack message: " + json.dumps(arguments))
    return session, card_of(events)


def _stored(card: Json) -> Card:
    found = find_card(connect(), card["id"])
    assert found is not None
    return found


def _wait_for(done: Callable[[], bool]) -> None:
    deadline = time.monotonic() + HANG_GUARD
    while not done():
        assert time.monotonic() < deadline, "the engine never got there"
        time.sleep(0.02)


def _posted(fake_slack: FakeSlack, channel: str) -> list[str]:
    """The text, as Slack keeps it, of each message the user posted in `channel`."""
    return [
        post.text
        for post in fake_slack.content(ESOTERIA).posts
        if post.channel_id == channel and post.user == "U0VIVEK"
    ]


def test_a_slack_message_goes_out_as_exactly_the_words_the_user_approved(
    rpc: Rpc, fake_openai: FakeOpenAI, fake_slack: FakeSlack
) -> None:
    _, card = _proposed(rpc, fake_openai, TO_DEALS)

    decide(rpc, card, "approve")

    assert updates_until_settled(rpc)[-1]["status"] == "sent"
    [posted] = fake_slack.calls("chat.postMessage")
    assert posted.form == {"channel": "C0DEALS", "text": WORDS}
    assert _posted(fake_slack, "C0DEALS") == [AS_SLACK_KEEPS_THEM]


def test_a_slack_post_whose_answer_was_lost_is_found_by_its_words_as_slack_gives_them_back(
    rpc: Rpc, fake_openai: FakeOpenAI, fake_slack: FakeSlack
) -> None:
    session, card = _proposed(rpc, fake_openai, TO_DEALS)
    fake_slack.drop("chat.postMessage")

    decide(rpc, card, "approve")

    settled = updates_until_settled(rpc)[-1]
    assert (settled["status"], settled["result_id"]) == ("sent", "1791558000.000001")
    assert settled["link"] == "https://esoteria.slack.com/archives/C0DEALS/p1791558000000001"
    assert _stored(card).outcome == {"said": FOUND}
    assert _posted(fake_slack, "C0DEALS") == [AS_SLACK_KEEPS_THEM]
    # The turn that drafted it, and the one Send woke (`api/chat_wakes.py`): neither asks.
    tasks = rpc.call("task.list", {"session_id": session})["tasks"]
    assert all(task["wait_reason"] != "reconciliation" for task in tasks)


def test_a_reply_whose_answer_was_lost_is_found_in_its_thread(
    rpc: Rpc, fake_openai: FakeOpenAI, fake_slack: FakeSlack
) -> None:
    _, card = _proposed(
        rpc, fake_openai, {"channel": "C0ACME", "thread_ts": ASKED, "text": "Thursday works."}
    )
    fake_slack.drop("chat.postMessage")

    decide(rpc, card, "approve")

    assert updates_until_settled(rpc)[-1]["status"] == "sent"
    assert _stored(card).outcome == {"said": FOUND}
    [looked] = fake_slack.calls("conversations.replies")[-1:]
    assert (looked.form["channel"], looked.form["ts"]) == ("C0ACME", ASKED)


def test_a_file_share_whose_answer_was_lost_is_found_by_its_words(
    rpc: Rpc, fake_openai: FakeOpenAI, fake_slack: FakeSlack
) -> None:
    fake_slack.content(ESOTERIA).add(SlackFile("F0TERMS", "terms.pdf", b"%PDF terms"))
    terms = "https://esoteria.slack.com/files/U0RAJ/F0TERMS/terms.pdf"
    _, card = _proposed(
        rpc,
        fake_openai,
        {"link": ASKED_LINK, "text": "Here are the terms.", "files": [{"file_id": terms}]},
    )
    fake_slack.drop("files.completeUploadExternal")

    decide(rpc, card, "approve")

    assert updates_until_settled(rpc)[-1]["status"] == "sent"
    assert _stored(card).outcome == {"said": FOUND}
    assert len(fake_slack.calls("files.completeUploadExternal")) == 1


def test_the_same_words_from_someone_else_are_not_the_users_message(
    rpc: Rpc, fake_openai: FakeOpenAI, fake_slack: FakeSlack, clock: MovableClock
) -> None:
    _, card = _proposed(rpc, fake_openai, TO_DEALS)
    fake_slack.time_out("chat.postMessage")

    decide(rpc, card, "approve")
    _wait_for(lambda: _stored(card).status == "unknown")
    fake_slack.content(ESOTERIA).add(
        SlackPost("C0DEALS", "U0SAM", "1791558010.000009", AS_SLACK_KEEPS_THEM)
    )
    clock.now += timedelta(minutes=3)

    settled = updates_until_settled(rpc)[-1]
    assert (settled["status"], settled["problem"]) == ("failed", NOT_THERE)


def test_a_slack_post_that_never_went_shows_not_sent_once_it_could_no_longer_land(
    rpc: Rpc, fake_openai: FakeOpenAI, fake_slack: FakeSlack, clock: MovableClock
) -> None:
    session, card = _proposed(rpc, fake_openai, TO_DEALS)
    fake_slack.time_out("chat.postMessage")

    decide(rpc, card, "approve")
    _wait_for(lambda: len(fake_slack.calls("conversations.history")) == 1)
    # Not there yet, but it could still land: Atlas says it is checking, and nobody is asked.
    checking = [e["payload"]["card"] for e in rpc.received() if e["type"] == "approval.update"][-1]
    assert (checking["status"], checking["checking"], checking["problem"]) == (
        "unknown",
        True,
        None,
    )
    # The turn that drafted it, and the one Send woke (`api/chat_wakes.py`): neither asks.
    tasks = rpc.call("task.list", {"session_id": session})["tasks"]
    assert all(task["wait_reason"] != "reconciliation" for task in tasks)
    clock.now += timedelta(minutes=3)

    settled = updates_until_settled(rpc)[-1]
    assert (settled["status"], settled["problem"]) == ("failed", NOT_THERE)

    fake_slack.answer_again("chat.postMessage")
    decide(rpc, card, "try_again")
    assert updates_until_settled(rpc)[-1]["status"] == "sent"
    assert _posted(fake_slack, "C0DEALS") == [AS_SLACK_KEEPS_THEM]


def test_try_again_on_a_slack_post_that_went_after_all_posts_nothing_more(
    rpc: Rpc, fake_openai: FakeOpenAI, fake_slack: FakeSlack, clock: MovableClock
) -> None:
    _, card = _proposed(rpc, fake_openai, TO_DEALS)
    fake_slack.fail("chat.postMessage", "internal_error")
    decide(rpc, card, "approve")
    assert updates_until_settled(rpc)[-1]["status"] == "failed"
    fake_slack.answer_again("chat.postMessage")
    # Slack posted it after all, and lists it only now.
    fake_slack.content(ESOTERIA).add(
        SlackPost("C0DEALS", "U0VIVEK", "1791558030.000009", AS_SLACK_KEEPS_THEM)
    )
    clock.now += timedelta(minutes=3)

    decide(rpc, card, "try_again")

    assert updates_until_settled(rpc)[-1]["status"] == "sent"
    assert _stored(card).outcome == {"said": FOUND}
    assert len(fake_slack.calls("chat.postMessage")) == 1


def test_looking_for_a_message_to_a_dm_never_opened_opens_none(
    rpc: Rpc, fake_openai: FakeOpenAI, fake_slack: FakeSlack, clock: MovableClock
) -> None:
    # The user has no DM with Priya yet: only an approved card opens one.
    _, card = _proposed(rpc, fake_openai, {"people": ["Priya Rao"], "text": "Thursday works."})
    fake_slack.fail("conversations.open", "internal_error")
    decide(rpc, card, "approve")
    assert updates_until_settled(rpc)[-1]["status"] == "failed"
    fake_slack.answer_again("conversations.open")
    clock.now += timedelta(minutes=3)

    decide(rpc, card, "try_again")

    assert updates_until_settled(rpc)[-1]["status"] == "sent"
    # One open for each try; the look between them opened nothing.
    assert len(fake_slack.calls("conversations.open")) == 2
    assert _posted(fake_slack, "DU0PRIYA") == ["Thursday works."]


def test_a_lost_slack_answer_slack_then_cant_be_asked_about_still_asks_the_user(
    rpc: Rpc, fake_openai: FakeOpenAI, fake_slack: FakeSlack
) -> None:
    session, card = _proposed(rpc, fake_openai, TO_DEALS)
    fake_slack.drop("chat.postMessage")
    fake_slack.fail("conversations.history", "internal_error")

    decide(rpc, card, "approve")

    settled = updates_until_settled(rpc)[-1]
    assert (settled["status"], settled["problem"]) == ("unknown", UNKNOWN_SLACK)
    [task] = rpc.call("task.list", {"session_id": session})["tasks"]
    assert (task["status"], task["wait_reason"]) == ("waiting", "reconciliation")
