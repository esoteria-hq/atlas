"""`atlas trace why` answers for every source, not only mail: what each reader passed over on
purpose (a first read taken as already known, a webhook delivery to a routine not switched on)."""

import time
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from atlas.api.app import create_app
from atlas.integrations.providers import Providers
from tests.api.google_accounts import connect_microsoft
from tests.api.model_calls import wait_calls
from tests.api.rep_client import rep_client
from tests.api.rpc import Rpc
from tests.api.test_custom_webhooks import send
from tests.api.test_graph_mail_catchup import application
from tests.api.test_graph_scoped_pages import selected_binding, wait_health
from tests.api.test_slack_events import configured
from tests.fakes.clock import MovableClock
from tests.fakes.fake_microsoft import FakeMicrosoft
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.fake_slack import FakeSlack
from tests.trace_command_cases import atlas
from tests.waits import HANG_GUARD


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"observe_sources": True}


def _said(home: Path, words: str, *asked: str) -> str:
    deadline = time.monotonic() + HANG_GUARD
    while words not in (answer := atlas(home, "trace", "why", *asked)):
        assert time.monotonic() < deadline, answer
        time.sleep(0.1)
    return answer


def test_a_webhook_delivery_to_a_routine_not_switched_on_is_passed_over(
    rpc: Rpc,
    browser: TestClient,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    isolated_home: Path,
) -> None:
    routine = rpc.call(
        "routine.save",
        {
            "name": "PO webhook",
            "instruction": "Prepare the PO invoice.",
            "trigger": {"kind": "event", "source": "custom.webhook"},
            "enabled": False,
        },
    )["routine"]
    setup = rpc.call(
        "webhook.create",
        {
            "routine_id": routine["id"],
            "fields": [{"name": "buyer", "kind": "string", "required": True}],
        },
    )

    assert send(browser, clock, setup["route"], setup["secret"], "test").status_code == 202

    answer = _said(
        isolated_home,
        "passed over: its routine wasn't switched on, so the delivery started nothing",
        "--source",
        "webhook",
    )
    assert "PO webhook: po.ready" in answer
    assert not fake_openai.requests


def test_slacks_first_read_of_a_conversation_is_passed_over_as_already_known(
    fake_slack: FakeSlack, fake_openai: FakeOpenAI, clock: MovableClock, isolated_home: Path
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
        configured(Rpc(socket), browser, fake_slack, fake_openai)
        deadline = time.monotonic() + HANG_GUARD
        while not fake_slack.calls("conversations.history"):
            assert time.monotonic() < deadline
            time.sleep(0.02)

        answer = _said(
            isolated_home,
            "passed over: its first read, which takes what is there as already known",
            "--source",
            "slack",
        )
    assert "C0DEAL" in answer


def test_teams_first_read_of_a_chat_is_passed_over_as_already_known(
    fake_microsoft: FakeMicrosoft,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    isolated_home: Path,
) -> None:
    resource = "chats/customer-chat/messages"
    fake_openai.reply("Connection assessed quietly.")
    fake_microsoft.answer("GET", "/" + resource, {"value": [{"id": "old-1"}]})
    with (
        rep_client(application(fake_openai, fake_microsoft, clock)) as browser,
        browser.websocket_connect("/ws") as socket,
    ):
        rpc = Rpc(socket)
        account = connect_microsoft(rpc, browser, fake_microsoft, "rep@contoso.com")
        wait_calls(rpc, fake_openai, 1)
        selected_binding(account, "teams", resource)
        wait_health(rpc, "Teams", "monitoring")
        clock.now += timedelta(seconds=1)

        answer = _said(
            isolated_home,
            "passed over: its first read, which takes what is there as already known",
            "--source",
            "teams",
        )
    assert resource in answer
