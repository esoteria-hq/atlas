"""What never becomes a memory line from the user's own email (.scratch/atlas-memory/spec.md, The
Rolodex and Memory upkeep): a Vault detail, in the summary or the source, and quoted or forwarded
text; and what Atlas read into the user's email is kept as inferred, not as what they said."""

import base64
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from atlas import config
from atlas.memory.daily import Said
from atlas.memory.evidence import parse
from atlas.memory.handover import hand_over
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
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.google_data import Mail
from tests.fakes.side_calls import is_memory_upkeep_call


@pytest.mark.parametrize("secret_in_summary", [True, False])
def test_email_handovers_never_store_vault_details_in_the_summary_or_source(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    isolated_home: Path,
    monkeypatch: pytest.MonkeyPatch,
    secret_in_summary: bool,
) -> None:
    monkeypatch.setenv("ATLAS_VAULT_KEY", base64.urlsafe_b64encode(bytes(range(32))).decode())
    mail_connected(rpc, browser, fake_google)
    rpc.call(
        "vault.save",
        {"kind": "contact", "details": {"label": "Mom", "phones": ["+91 98200 12345"]}},
    )
    words = "Mom's number is +91 98200 12345; it is in the Vault"
    priya_and_the_users_reply(fake_google, words)
    line = (
        "Mom's number is +91 98200 12345" if secret_in_summary else "Mom's number is in the Vault"
    )

    [answer] = read_by_the_hourly_reading(fake_openai, clock, you_said(words, line))

    assert "error" in answer
    assert daily(isolated_home) == []


def test_quoted_or_forwarded_text_in_the_users_email_never_becomes_a_line(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    isolated_home: Path,
) -> None:
    mail_connected(rpc, browser, fake_google)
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
        # Priya's own message in the thread is hers, not the user's.
        you_said("Our budget is $30 a seat", "Budget is $30 a seat", message_id="t-pricing-1"),
    )

    assert [("error" in each) for each in told] == [True, True, True]
    assert daily(isolated_home) == []
    clock.now = at(12, 15)
    until(lambda: checked_at() == at(12, 15).timestamp(), "the next check")
    time.sleep(0.5)
    assert upkeeps(fake_openai) == []
    assert lines_on_disk(isolated_home, "MEMORY.md") == []


def test_what_atlas_read_into_the_users_own_email_is_kept_as_inferred(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock, isolated_home: Path
) -> None:
    config.save_rep_timezone("UTC")
    until(lambda: checked_at() == clock.now.timestamp(), "the upkeep's first check")
    wrote = "our fintech clients keep asking for SSO"
    handed = hand_over(
        "Has fintech clients", "facts", Said("email", wrote, "t-sso", None, at(3, 30), to="Priya")
    )
    assert handed is not None
    fake_openai.reply(
        {
            "learnings": [
                {
                    "kind": "fact",
                    "section": "facts",
                    "scope": "always",
                    "change": "add",
                    "line": "Sells mostly to fintech startups",
                    "replaces": None,
                    "words": "our fintech clients",
                    "message_id": handed.id,
                    "inferred": True,
                    "about": None,
                    "about_kind": None,
                }
            ]
        },
        when=is_memory_upkeep_call,
    )

    clock.now = at(4, 30)
    until(lambda: lines_on_disk(isolated_home, "MEMORY.md") != [], "the learning kept")

    [line] = lines_on_disk(isolated_home, "MEMORY.md")
    evidence = parse(line.evidence)
    assert evidence is not None
    assert (line.text, evidence.where, evidence.inferred) == (
        "Sells mostly to fintech startups",
        "email",
        True,
    )
