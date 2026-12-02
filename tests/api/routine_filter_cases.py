"""What the routine filter tests share (tests/api/test_routine_filters_*.py): the engine's options,
an email or Slack routine saved with its filters, a new email in a connected Gmail account, the
about checks asked, and whether a change's run was the routine's."""

import json
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.api.model_calls import wait_calls
from tests.api.rpc import Rpc
from tests.api.test_google_events import ROUTE, gmail_door, wait_watches
from tests.api.test_slack_events import ROOT
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.side_calls import is_about_check_call

INSTRUCTION = "Prepare only the invoice handoff"
# The mailbox test_google_events' `gmail_door` connects.
WATCHED = "rep@acme.com"  # allow-word: rep - the address gmail_door connects


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"observe_sources": True}


def slack_routine(rpc: Rpc, account: str, **filters: object) -> dict[str, Any]:
    return rpc.call(
        "routine.save",
        {
            "name": "PO invoice handoff",
            "instruction": INSTRUCTION,
            "trigger": {
                "kind": "event",
                "source": "slack.thread",
                "connection_id": account,
                "resource": "C0DEAL:" + ROOT,
                **filters,
            },
        },
    )["routine"]


def about_checks(model: FakeOpenAI) -> list[dict[str, Any]]:
    return [body for body in model.side_requests if is_about_check_call(body)]


def ran_the_routine(rpc: Rpc, model: FakeOpenAI, routine: dict[str, Any], calls: int) -> bool:
    """Whether the change's run (the `calls`th model call) was the routine's, not ambient work."""
    wait_calls(rpc, model, calls)
    opening = str(model.requests[calls - 1]["input"])
    owned = [c for c in rpc.call("execution.list")["cards"] if c["routine_id"] == routine["id"]]
    assert (INSTRUCTION in opening) == bool(owned)
    return INSTRUCTION in opening


def mail_routine(rpc: Rpc, account: str, **filters: object) -> dict[str, Any]:
    return rpc.call(
        "routine.save",
        {
            "name": "Buyer replies",
            "instruction": INSTRUCTION,
            "trigger": {
                "kind": "event",
                "source": "mail.changed",
                "connection_id": account,
                **filters,
            },
        },
    )["routine"]


def new_mail(
    rpc: Rpc,
    browser: TestClient,
    google: FakeGoogle,
    clock: MovableClock,
    callback_sender: Any,
    headers: dict[str, str] | None = None,
) -> None:
    """An email from buyer@acme.com arrives and Gmail's push tells Atlas; Gmail stamps it as
    passing sender checks unless `headers` say otherwise."""
    import base64

    from tests.api.google_push_tokens import token
    from tests.fakes.google_data import Mail

    callback, sender = callback_sender
    google.mailbox(WATCHED).add(
        Mail(
            "approval-thread",
            sender="Buyer <buyer@acme.com>",
            subject="Approval",
            text="The PO has been signed. Please prepare the next stage.",
            received=int(clock().timestamp() * 1000),
            headers=headers or {},
        )
    )
    encoded = base64.b64encode(
        json.dumps({"emailAddress": WATCHED, "historyId": 4410924}).encode()
    ).decode()
    notice = {
        "subscription": "projects/atlas-project/subscriptions/mail",
        "message": {"messageId": "notice-1", "publishTime": clock().isoformat(), "data": encoded},
    }
    response = browser.post(
        "/events/google/" + ROUTE,
        json=notice,
        headers={"Authorization": "Bearer " + token(google, callback, sender)},
    )
    assert response.status_code == 202


def gmail_account(
    rpc: Rpc, browser: TestClient, google: FakeGoogle, model: FakeOpenAI, clock: MovableClock
) -> tuple[str, Any]:
    door = gmail_door(rpc, browser, google, model, clock)
    wait_watches(google, 1)
    account = next(
        account["id"]
        for account in rpc.call("connection.list")["connections"]
        if account["provider"] == "google"
    )
    return account, door


# Exchange's own checks on a message whose From was forged.
SPOOFED = (
    "spf=fail smtp.mailfrom=spoof.example; dmarc=fail action=quarantine header.from=contoso.com"
)
