"""A routine's `from` and `about` filters are saved, listed and edited with its trigger, by the user
or the routine tool, and only email and Slack routines take them."""

import pytest
from fastapi.testclient import TestClient

from tests.api.event_routine_cases import warm
from tests.api.routine_filter_cases import INSTRUCTION, gmail_account, slack_routine
from tests.api.routine_filter_cases import app_options as app_options
from tests.api.rpc import Rpc, RpcError
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.fake_slack import FakeSlack


def test_filters_are_saved_listed_and_edited_with_the_trigger(
    rpc: Rpc,
    browser: TestClient,
    fake_slack: FakeSlack,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    account = warm(rpc, browser, fake_slack, fake_openai, clock)
    saved = slack_routine(rpc, account, sent_by=["Kofi", "acme.com"], about="The field visit")
    (listed,) = rpc.call("routine.list")["routines"]
    assert listed["trigger"]["sent_by"] == ["Kofi", "acme.com"]
    assert listed["trigger"]["about"] == "The field visit"

    edited = rpc.call(
        "routine.save",
        {
            "id": saved["id"],
            "expected_revision": saved["revision"],
            "name": "PO invoice handoff",
            "instruction": INSTRUCTION,
            "trigger": {**listed["trigger"], "sent_by": ["Kofi"], "about": None},
        },
    )["routine"]

    assert edited["trigger"]["sent_by"] == ["Kofi"] and edited["trigger"]["about"] is None
    (listed,) = rpc.call("routine.list")["routines"]
    assert listed["trigger"]["sent_by"] == ["Kofi"] and listed["trigger"]["about"] is None


@pytest.mark.parametrize("source", ["linear.issue", "google.calendar", "custom.webhook"])
def test_only_email_and_slack_routines_take_filters(
    rpc: Rpc,
    browser: TestClient,
    fake_slack: FakeSlack,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    source: str,
) -> None:
    account = warm(rpc, browser, fake_slack, fake_openai, clock)
    with pytest.raises(RpcError, match="Check trigger"):
        rpc.call(
            "routine.save",
            {
                "name": "Narrowed",
                "instruction": INSTRUCTION,
                "trigger": {
                    "kind": "event",
                    "source": source,
                    "connection_id": account,
                    "sent_by": ["Kofi"],
                },
            },
        )


def test_the_routine_tool_saves_an_email_routines_from_and_about(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    from tests.api.routine_tool_calls import creates

    account, _ = gmail_account(rpc, browser, fake_google, fake_openai, clock)
    creates(
        fake_openai,
        {
            "name": "Kofi's visit dates",
            "prompt": "Tell me here when Kofi replies about the visit dates.",
            "trigger": {
                "type": "event",
                "source": "mail.changed",
                "connection_id": account,
                "sent_by": ["kofi@acme.com"],
                "about": "The field visit dates",
            },
        },
    )
    fake_openai.reply("Saved.")
    rpc.submit(rpc.call("session.create")["session_id"], "Tell me when Kofi replies on the dates")

    (listed,) = rpc.call("routine.list")["routines"]
    assert listed["trigger"]["sent_by"] == ["kofi@acme.com"]
    assert listed["trigger"]["about"] == "The field visit dates"
    (offered,) = [t for t in fake_openai.requests[-1]["tools"] if t.get("name") == "UpdateRoutine"]
    trigger = offered["parameters"]["properties"]["trigger"]["properties"]
    assert {"sent_by", "about"} <= set(trigger)
