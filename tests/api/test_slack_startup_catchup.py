"""Slack changes made while the engine is down are read once after restart."""

import json
import time
from contextlib import closing
from datetime import timedelta
from typing import Any

import pytest
from fastapi import FastAPI

from atlas.api.app import create_app
from atlas.integrations.providers import Providers
from atlas.store import db, observations
from tests.api.model_calls import wait_calls
from tests.api.rep_client import rep_client
from tests.api.rpc import Rpc
from tests.api.test_instant_sources import eventually
from tests.api.test_slack_events import WORKSPACE, configured, deliver, payload
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.fake_slack import FakeSlack
from tests.fakes.fake_typesafe import FakeTypeSafe
from tests.fakes.slack_content import SlackPost
from tests.waits import HANG_GUARD


@pytest.mark.parametrize("threaded", [False, True])
def test_slack_restart_recovers_an_unreceived_message_once_then_never_polls(
    fake_slack: FakeSlack, fake_openai: FakeOpenAI, clock: MovableClock, threaded: bool
) -> None:
    def engine() -> FastAPI:
        return create_app(
            openai=fake_openai.client(),
            providers=Providers(fake_slack.provider()),
            clock=clock,
            observe_sources=True,
            learn_your_voice=False,
        )

    with rep_client(engine()) as browser, browser.websocket_connect("/ws") as socket:
        rpc = Rpc(socket)
        configured(rpc, browser, fake_slack, fake_openai)
        deadline = time.monotonic() + HANG_GUARD
        while not fake_slack.calls("conversations.history"):
            assert time.monotonic() < deadline
            time.sleep(0.02)
        time.sleep(0.7)
        assert len(fake_openai.requests) == 1

    clock.now += timedelta(hours=1)
    fake_slack.content(WORKSPACE).add(
        SlackPost(
            "C0DEAL",
            "U2",
            str(clock().timestamp()),
            "Buyer approved the renewal while Atlas was down.",
            thread_ts="1791558000.000100" if threaded else None,
        )
    )
    fake_openai.reply("The renewal change was assessed quietly.")
    with rep_client(engine()) as browser, browser.websocket_connect("/ws") as socket:
        rpc = Rpc(socket)
        wait_calls(rpc, fake_openai, 2)
        assert "approved the renewal while Atlas was down" in str(fake_openai.requests[-1]["input"])
        reads = len(fake_slack.calls("conversations.history"))
        clock.now += timedelta(days=1)
        time.sleep(1.2)
        assert len(fake_slack.calls("conversations.history")) == reads
        stamp = str(clock().timestamp())
        fake_slack.content(WORKSPACE).add(
            SlackPost("C0DEAL", "U2", stamp, "The buyer confirmed the delivery online.")
        )
        notice = json.loads(payload("OnlineDelivery"))
        notice["event"]["ts"] = notice["event"]["event_ts"] = stamp
        fake_openai.reply("The online confirmation was assessed quietly.")
        assert deliver(browser, clock, json.dumps(notice).encode()).status_code == 202
        wait_calls(rpc, fake_openai, 3)

    with rep_client(engine()) as browser, browser.websocket_connect("/ws") as socket:
        rpc = Rpc(socket)
        time.sleep(1.2)
        assert len(fake_openai.requests) == 3


# A message posted while the engine was down, and the thread a reply to it joins.
_SAID = "Buyer approved the renewal during the restart."
_ROOT = "1791558000.000100"


def _posted_while_down(
    fake_slack: FakeSlack,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    *,
    threaded: bool,
    author: str = "U2",
    decider: FakeTypeSafe | None = None,
) -> str:
    """Connect Slack and stop the engine, then post `_SAID` as Slack's delivery of it fails:
    the message's timestamp."""
    with (
        rep_client(slack_engine(fake_slack, fake_openai, clock, decider)) as browser,
        browser.websocket_connect("/ws") as socket,
    ):
        rpc = Rpc(socket)
        configured(rpc, browser, fake_slack, fake_openai)
        eventually(lambda: len(fake_slack.calls("conversations.history")), bool)
        time.sleep(0.7)
    clock.now += timedelta(hours=1)
    stamp = str(clock().timestamp())
    fake_slack.content(WORKSPACE).add(
        SlackPost("C0DEAL", author, stamp, _SAID, thread_ts=_ROOT if threaded else None)
    )
    return stamp


def _retried(stamp: str, *, threaded: bool, author: str = "U2") -> bytes:
    """Slack's retry of the delivery that failed during the restart."""
    retried = json.loads(payload("FailedDuringRestart"))
    retried["event"].update({"ts": stamp, "event_ts": stamp, "text": _SAID, "user": author})
    if threaded:
        retried["event"]["thread_ts"] = _ROOT
    return json.dumps(retried).encode()


def _kept(event_id: str) -> tuple[str | None, dict[str, Any]]:
    """Why the change Slack's delivery `event_id` brought was closed, and what it keeps."""
    with closing(db.connect()) as database:
        row = database.execute(
            "SELECT closed_reason,context_json FROM proactive_observations WHERE version=?",
            (event_id,),
        ).fetchone()
    assert row is not None, "the delivery was never kept"
    return row[0], json.loads(row[1])


@pytest.mark.parametrize(("threaded", "author"), [(False, "U2"), (True, "U1")])
def test_a_message_the_catch_up_found_wakes_atlas_once_when_slack_delivers_it_late(
    fake_slack: FakeSlack,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    threaded: bool,
    author: str,
) -> None:
    """Slack retries a delivery that failed during a restart: the catch-up's Wake-up has read that
    message, so the retry starts no second one. It is still kept as the message it is (its own
    time, words and author, for routine filters and `atlas trace why`), and the user's own reply
    in it shows they answered."""
    stamp = _posted_while_down(fake_slack, fake_openai, clock, threaded=threaded, author=author)
    fake_openai.reply("The renewal change was assessed quietly.")
    with (
        rep_client(slack_engine(fake_slack, fake_openai, clock)) as browser,
        browser.websocket_connect("/ws") as socket,
    ):
        rpc = Rpc(socket)
        wait_calls(rpc, fake_openai, 2)
        assert "approved the renewal during the restart" in str(fake_openai.requests[-1]["input"])
        clock.now += timedelta(minutes=1)
        fake_openai.reply("The same message again.")
        delivered = deliver(browser, clock, _retried(stamp, threaded=threaded, author=author))
        assert delivered.status_code == 202
        reason, context = eventually(
            lambda: _kept("FailedDuringRestart"), lambda kept: kept[0] is not None
        )
        assert reason == (
            "the startup catch-up's Wake-up already read this conversation after the message"
        )
        assert (context["message_ts"], context["preview"]) == (stamp, _SAID)
        assert context["from_user"] is (author == "U1")
        time.sleep(1.2)
        assert len(fake_openai.requests) == 2
    with closing(db.connect()) as database:
        found, since = database.execute(
            "SELECT id,received_at FROM proactive_observations "
            "WHERE json_extract(context_json,'$.transport')='startup_catchup'"
        ).fetchone()
        assert observations.replied_since(database, found, since) is (author == "U1")


@pytest.mark.parametrize("threaded", [False, True])
def test_a_message_the_catch_up_judged_without_its_words_wakes_atlas_when_slack_delivers_it(
    fake_slack: FakeSlack, fake_openai: FakeOpenAI, clock: MovableClock, threaded: bool
) -> None:
    """The catch-up's change carries no words, so a Decision model that wakes only on the words
    leaves it asleep: Slack's retry, which carries them, is then the message's one Wake-up."""
    decider = FakeTypeSafe(yes={"buyer": 0.9}, needs=_SAID)
    stamp = _posted_while_down(fake_slack, fake_openai, clock, threaded=threaded, decider=decider)
    with (
        rep_client(slack_engine(fake_slack, fake_openai, clock, decider)) as browser,
        browser.websocket_connect("/ws") as socket,
    ):
        rpc = Rpc(socket)
        eventually(lambda: len(decider.states), bool)
        time.sleep(0.7)
        assert _SAID not in decider.states[0]
        assert len(fake_openai.requests) == 1
        clock.now += timedelta(minutes=1)
        fake_openai.reply("The renewal was assessed quietly.")
        assert deliver(browser, clock, _retried(stamp, threaded=threaded)).status_code == 202
        wait_calls(rpc, fake_openai, 2)
        assert _SAID in str(fake_openai.requests[-1]["input"])


def test_a_message_whose_catch_up_look_failed_wakes_atlas_when_slack_delivers_it(
    fake_slack: FakeSlack, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    """The catch-up's Wake-up failed before it could read the conversation, so Slack's retry of
    the message is a new look, not a duplicate of one that never happened."""
    stamp = _posted_while_down(fake_slack, fake_openai, clock, threaded=False)
    fake_openai.fail(400, "invalid_request_error")
    with (
        rep_client(slack_engine(fake_slack, fake_openai, clock)) as browser,
        browser.websocket_connect("/ws") as socket,
    ):
        rpc = Rpc(socket)
        wait_calls(rpc, fake_openai, 2)
        assert [task["status"] for task in rpc.call("task.list")["tasks"]][-1] == "failed"
        clock.now += timedelta(minutes=1)
        fake_openai.reply("The renewal was assessed quietly.")
        assert deliver(browser, clock, _retried(stamp, threaded=False)).status_code == 202
        wait_calls(rpc, fake_openai, 3)
        assert _SAID in str(fake_openai.requests[-1]["input"])


def test_restart_recovers_a_changed_reply_omitted_from_a_later_live_snapshot(
    fake_slack: FakeSlack, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    from dataclasses import replace

    root = "1791558000.000100"
    content = fake_slack.content(WORKSPACE)
    for number in range(105):
        content.add(
            SlackPost(
                "C0DEAL",
                "U2",
                f"1791558000.{number + 200:06d}",
                "Original reply " + str(number),
                thread_ts=root,
            )
        )

    with (
        rep_client(slack_engine(fake_slack, fake_openai, clock)) as browser,
        browser.websocket_connect("/ws") as socket,
    ):
        rpc = Rpc(socket)
        configured(rpc, browser, fake_slack, fake_openai)
        deadline = time.monotonic() + HANG_GUARD
        while True:
            with closing(db.connect()) as database:
                complete = database.execute(
                    "SELECT 1 FROM source_positions WHERE product LIKE 'startup:slack:%' "
                    "AND marker='ready' AND cursor IS NULL"
                ).fetchone()
            if complete:
                break
            assert time.monotonic() < deadline
            time.sleep(0.02)
        content.posts[104] = replace(
            content.posts[104], text="The hidden older reply changed offline."
        )
        clock.now += timedelta(hours=1)
        fake_openai.reply("Assessed the visible conversation page quietly.")
        assert deliver(browser, clock, payload("LaterPartialRead")).status_code == 202
        wait_calls(rpc, fake_openai, 2)
        assert "hidden older reply changed" not in str(fake_openai.requests[-1]["input"])

    fake_openai.reply("Recovered the changed older reply quietly.")
    with (
        rep_client(slack_engine(fake_slack, fake_openai, clock)) as browser,
        browser.websocket_connect("/ws") as socket,
    ):
        rpc = Rpc(socket)
        wait_calls(rpc, fake_openai, 3)
        assert "startup_catchup" in str(fake_openai.requests[-1]["input"])


def slack_engine(
    fake_slack: FakeSlack,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    decider: FakeTypeSafe | None = None,
) -> FastAPI:
    return create_app(
        openai=fake_openai.client(),
        providers=Providers(fake_slack.provider()),
        clock=clock,
        observe_sources=True,
        learn_your_voice=False,
        decider=decider,
    )


@pytest.mark.parametrize("change", ["edit", "delete"])
def test_repeated_slack_transitions_are_distinct_after_each_restart(
    fake_slack: FakeSlack, fake_openai: FakeOpenAI, clock: MovableClock, change: str
) -> None:
    from dataclasses import replace

    with (
        rep_client(slack_engine(fake_slack, fake_openai, clock)) as browser,
        browser.websocket_connect("/ws") as socket,
    ):
        rpc = Rpc(socket)
        configured(rpc, browser, fake_slack, fake_openai)
        eventually(lambda: len(fake_slack.calls("conversations.history")), bool)
        time.sleep(0.7)
    content = fake_slack.content(WORKSPACE)
    original = content.posts[-1]
    for number in range(3):
        if change == "edit":
            content.posts[-1] = replace(
                original, text="Changed state B" if number % 2 == 0 else original.text
            )
        else:
            content.posts = [] if number % 2 == 0 else [original]
        clock.now += timedelta(hours=1)
        fake_openai.reply("Assessed this distinct Slack transition quietly.")
        with (
            rep_client(slack_engine(fake_slack, fake_openai, clock)) as browser,
            browser.websocket_connect("/ws") as socket,
        ):
            rpc = Rpc(socket)
            wait_calls(rpc, fake_openai, number + 2)
            assert len(fake_openai.requests) == number + 2
