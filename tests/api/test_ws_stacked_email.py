"""Connected sales email waits for Send and preserves current recipient exclusions."""

from contextlib import closing

import pytest
from fastapi.testclient import TestClient

from atlas.store.db import connect
from atlas.store.left_out import leave_out
from tests.api.google_accounts import connect_google
from tests.api.rpc import Rpc
from tests.api.test_ws_approvals import decide, updates_until_settled
from tests.api.tool_runs import tool_output
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_mcp_vendor import VendorUser
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.fake_rest_vendor import FakeRestVendor


@pytest.mark.parametrize(
    ("excluded", "field", "address"),
    [
        ("none", "to", "priya@acme.com"),
        ("address", "to", "priya@acme.com"),
        ("name", "to", "priya@acme.com"),
        ("address", "to", "Priya Shah <priya@acme.com>"),
        ("address", "cc", "Priya Shah <priya@acme.com>"),
        ("address", "bcc", "Priya Shah <priya@acme.com>"),
    ],
)
def test_requested_connected_sales_email_waits_for_send_and_checks_exclusions(
    excluded: str,
    field: str,
    address: str,
    rpc: Rpc,
    browser: TestClient,
    fake_openai: FakeOpenAI,
    fake_google: FakeGoogle,
) -> None:
    account = "rep@acme.com"
    connect_google(rpc, browser, fake_google, account)
    if excluded != "none":
        with closing(connect()) as database:
            leave_out(
                database,
                email="priya@acme.com" if excluded == "address" else "",
                name="Priya Shah",
                company="Acme",
                now=2.0,
            )
    arguments = {
        "account": account,
        "to": ["eligible@acme.com"],
        "subject": "Hello",
        "body": "Hi Priya",
    }
    arguments[field] = [address]
    fake_openai.reply(
        ToolCall(
            "email_send",
            arguments,
            call_id="send",
        )
    )
    fake_openai.reply("The outreach is ready for Send.")
    rpc.submit(
        rpc.call("session.create")["session_id"],
        "Send this sales outreach through my connected mailbox to Priya: Hello / Hi Priya.",
    )
    result = tool_output(fake_openai, "send")
    assert fake_google.sent(account) == []
    if excluded == "none":
        [card] = rpc.call("approval.list")["cards"]
        assert card["id"] == result["approval_id"]
        assert card["kind"] == "email.send"
        assert card["status"] == "pending"
        assert card["body"]["email"]["body"] == "Hi Priya"
        decide(rpc, card, "approve", {"body": "The reviewed outreach"})
        assert updates_until_settled(rpc)[-1]["status"] == "sent"
        [sent] = fake_google.sent(account)
        assert sent.body() == "The reviewed outreach\n"
    else:
        assert "exclusion" in result["error"].lower()
        assert fake_google.sent(account) == []
    assert rpc.call("approval.list")["cards"] == []


def test_email_only_paid_batch_cannot_resolve_a_name_only_exclusion(
    rpc: Rpc, fake_openai: FakeOpenAI, fake_api_apps: dict[str, "FakeRestVendor"]
) -> None:
    fake = fake_api_apps["icypeas"]
    fake.give_key("icy-test-key", VendorUser("rep@acme.com", name="Rep", team="1001"))
    rpc.call("connection.add_key", {"connector": "icypeas", "key": "icy-test-key", "settings": {}})
    with closing(connect()) as database:
        leave_out(database, name="Priya Shah", company="Acme", now=2.0)
    fake.calls.clear()
    fake_openai.reply(
        ToolCall(
            "RunAppAction",
            {
                "app": "icypeas",
                "action": "reverseEmailLookups",
                "arguments": {"data": ["priya@acme.com"]},
            },
            call_id="lookup",
        )
    )
    fake_openai.reply("Resolve the excluded identity first.")
    rpc.submit(
        rpc.call("session.create")["session_id"], "Look up this buyer's profile using Icypeas."
    )
    assert "resolve" in tool_output(fake_openai, "lookup")["error"].lower()
    assert fake.calls == []
