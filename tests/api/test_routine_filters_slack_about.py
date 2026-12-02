"""A Slack routine narrowed by what a message is about: a message the about check rejects reaches
Atlas's ambient work and an unsure one runs the routine, and the filters read the message that
changed even when newer replies came."""

import json
from contextlib import closing

import pytest
from fastapi.testclient import TestClient

from atlas.store.db import connect
from atlas.store.usage import calls_of
from tests.api.event_routine_cases import warm
from tests.api.routine_filter_cases import about_checks, ran_the_routine, slack_routine
from tests.api.routine_filter_cases import app_options as app_options
from tests.api.rpc import Rpc
from tests.api.test_slack_events import ROOT, WORKSPACE, deliver, payload
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.fake_slack import FakeSlack, SlackMember
from tests.fakes.side_calls import is_about_check_call
from tests.fakes.slack_content import SlackPost


@pytest.mark.parametrize("edited", [False, True])
def test_slack_filters_read_the_message_that_changed_even_with_newer_replies(
    rpc: Rpc,
    browser: TestClient,
    fake_slack: FakeSlack,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    edited: bool,
) -> None:
    account = warm(rpc, browser, fake_slack, fake_openai, clock)
    routine = slack_routine(rpc, account, sent_by=["buyer@acme.com"], about="The PO")
    fake_slack.content(WORKSPACE).add(
        SlackMember("U3", "other@acme.com", real_name="Other"),
        SlackPost("C0DEAL", "U3", "1791558001.000100", "Lunch tomorrow?", thread_ts=ROOT),
    )
    changed = json.loads(payload("OriginalMessage"))
    if edited:
        changed["event"] = {
            "type": "message",
            "channel": "C0DEAL",
            "subtype": "message_changed",
            "ts": "1791558002.000100",
            "message": {"user": "U2", "ts": ROOT},
        }
    fake_openai.reply('{"verdict":"yes"}', when=is_about_check_call)
    fake_openai.reply("Looked at the PO quietly.")

    assert deliver(browser, clock, json.dumps(changed).encode()).status_code == 202

    assert ran_the_routine(rpc, fake_openai, routine, 3)
    (asked,) = about_checks(fake_openai)
    assert "The current PO is approved" in str(asked["input"])
    assert "Lunch tomorrow?" not in str(asked["input"])


@pytest.mark.parametrize(
    ("verdict", "runs"), [("no", False), ("yes", True), ("unsure", True), (None, True)]
)
def test_a_slack_message_the_about_check_rejects_reaches_ambient_work_and_an_unsure_one_runs(
    rpc: Rpc,
    browser: TestClient,
    fake_slack: FakeSlack,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    verdict: str | None,
    runs: bool,
) -> None:
    account = warm(rpc, browser, fake_slack, fake_openai, clock)
    routine = slack_routine(rpc, account, about="Replies about the field visit dates")
    if verdict is None:
        fake_openai.fail(400, when=is_about_check_call)
    else:
        fake_openai.reply(json.dumps({"verdict": verdict}), when=is_about_check_call)
    fake_openai.reply("Looked at the change quietly.")

    assert deliver(browser, clock, payload("About")).status_code == 202

    assert ran_the_routine(rpc, fake_openai, routine, 3) is runs
    if verdict is not None:
        (asked,) = about_checks(fake_openai)
        sent = str(asked["input"])
        assert "Replies about the field visit dates" in sent
        assert "The current PO is approved" in sent
        # Its cost is the routine filter's own, not the Rolodex's.
        with closing(connect()) as database:
            assert len(calls_of(database, "routine_filter")) == 1
            assert calls_of(database, "rolodex") == []
