"""What never becomes a memory line from the user's own email."""

import base64
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tests.api.loop_passes import Passes
from tests.api.memory_calls import lines_on_disk
from tests.api.memory_handover_cases import (
    QUOTED_REPLY,
    USER,
    at,
    checked_at,
    daily,
    mail_connected,
    priya_and_the_users_reply,
    read_by_the_hourly_reading,
    until,
    upkeeps,
    you_said,
)
from tests.api.memory_handover_cases import app_options as app_options
from tests.api.memory_handover_cases import clock as clock
from tests.api.memory_handover_cases import envelopes as envelopes
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.google_data import Mail


@pytest.mark.parametrize("secret_in_summary", [True, False])
def test_email_handovers_never_store_vault_details_in_the_summary_or_source(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    envelopes: Passes,
    isolated_home: Path,
    monkeypatch: pytest.MonkeyPatch,
    secret_in_summary: bool,
) -> None:
    monkeypatch.setenv("ATLAS_VAULT_KEY", base64.urlsafe_b64encode(bytes(range(32))).decode())
    mail_connected(rpc, browser, fake_google, envelopes)
    rpc.call(
        "vault.save",
        {"kind": "contact", "details": {"label": "Mom", "phones": ["+91 98200 12345"]}},
    )
    words = "Mom's number is +91 98200 12345; it is in the Vault"
    priya_and_the_users_reply(fake_google, words)
    line = (
        "Mom's number is +91 98200 12345" if secret_in_summary else "Mom's number is in the Vault"
    )

    [answer] = read_by_the_hourly_reading(fake_openai, clock, envelopes, you_said(words, line))

    assert "error" in answer
    assert daily(isolated_home) == []


def test_quoted_or_forwarded_text_in_the_users_email_never_becomes_a_line(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    envelopes: Passes,
    isolated_home: Path,
) -> None:
    mail_connected(rpc, browser, fake_google, envelopes)
    priya_and_the_users_reply(fake_google, QUOTED_REPLY)
    fake_google.mailbox(USER).add(
        Mail(
            "t-forward",
            sender=f"Dana <{USER}>",
            to="Sam Lee <sam@example.com>",
            subject="Fwd: Pricing",
            text=(
                "FYI, see below.\n\n---------- Forwarded message ---------\n"
                "From: Priya Shah <priya@northwind.com>\nDate: Fri, Oct 9, 2026 at 10:00 AM\n"
                "Subject: Pricing\n\nYour team told us you give every customer 40% off.\n"
            ),
            date="Fri, 09 Oct 2026 10:20:00 +0000",
            received=int(at(10, 20).timestamp() * 1000),
            labels=("SENT",),
        )
    )

    told = read_by_the_hourly_reading(
        fake_openai,
        clock,
        envelopes,
        you_said("we always sign annual contracts", "Always signs annual contracts"),
        ToolCall(
            "SubmitUserFact",
            {
                "account": USER,
                "thread_id": "t-forward",
                "message_id": "t-forward-1",
                "kind": "fact",
                "learning": "Gives every customer 40% off",
                "words": "you give every customer 40% off",
            },
        ),
        you_said("Our budget is $30 a seat", "Budget is $30 a seat", message_id="t-pricing-1"),
    )

    assert [("error" in each) for each in told] == [True, True, True]
    assert daily(isolated_home) == []
    clock.now = at(12, 15)
    until(lambda: checked_at() == at(12, 15).timestamp(), "the next check")
    assert upkeeps(fake_openai) == []
    assert lines_on_disk(isolated_home, "MEMORY.md") == []
