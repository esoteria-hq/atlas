"""Proof suite, sources: Gmail's push, each notice verified or refused, and the rows and Wake-ups it
leaves (docs/specs/2026-10-15-atlas-event-workflows.md)."""

import json
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas import paths
from atlas.source_event_route import MOST_BYTES
from tests.api.proactive_cases_sources import (
    Outcome,
    check,
    heard,
    nothing_on_its_way,
    read_and_admitted,
    rows,
    rows_of,
    spare_replies,
    wake_up_tasks,
)
from tests.api.proactive_cases_sources_google import GMAIL_PUSH, Push
from tests.api.proactive_cases_sources_google import app_options as app_options
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI


@pytest.mark.parametrize(("sends", "before", "outcome"), rows_of(GMAIL_PUSH))
def test_a_gmail_push(
    sends: tuple[Push, ...],
    before: str,
    outcome: Outcome,
    rpc: Rpc,
    browser: TestClient,
    fake_google: Any,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:

    from tests.api.google_push_tokens import token
    from tests.api.test_google_events import ROUTE as GOOGLE_ROUTE
    from tests.api.test_google_events import gmail_door, pubsub_push, wait_watches
    from tests.fakes.google_data import Mail

    callback, sender = gmail_door(rpc, browser, fake_google, fake_openai, clock)
    # Gmail's watch is set up and its first read done: from now on only a notice reads mail.
    wait_watches(fake_google, 1)
    nothing_on_its_way(rpc, fake_openai)
    if before.startswith("off"):
        paths.config_file().write_text("proactivity:\n  enabled: false\n")
    if before == "removed":
        account = next(c["id"] for c in rpc.call("connection.list")["connections"])
        rpc.call("connection.remove", {"connection_id": account})
    fake_google.mailbox("rep@acme.com").add(  # allow-word: rep
        Mail(
            "approval-thread",
            sender="buyer@acme.com",
            subject="Approval",
            text="The PO has been signed. Please prepare the next stage.",
            received=int(clock().timestamp() * 1000),
        )
    )
    woken, asked = wake_up_tasks(), len(fake_openai.requests)
    spare_replies(fake_openai, len(sends))
    for send, expected in zip(sends, outcome.heard, strict=True):
        body = pubsub_push(
            {"emailAddress": send.email, "historyId": 4410924}, send.message_id, clock
        )
        if send.data is not None:
            body["message"]["data"] = send.data
        headers = (
            {
                "Authorization": "Bearer "
                + token(
                    fake_google,
                    send.audience or callback,
                    send.sender or sender,
                    issued_ahead=send.issued_ahead,
                )
            }
            if send.token
            else {}
        )
        raw = json.dumps(body).encode() + (b" " * (MOST_BYTES + 1) if send.oversized else b"")
        response = browser.post(
            "/events/google/" + (send.route or GOOGLE_ROUTE), content=raw, headers=headers
        )
        heard(response, expected)
    if before == "off-then-on":
        read_and_admitted(fake_openai)
        assert not rows("mail.changed"), "mail was read while off"
        paths.config_file().write_text("proactivity:\n  enabled: true\n")
    check(rpc, fake_openai, "mail.changed", outcome, woken_before=woken, requests_before=asked)
