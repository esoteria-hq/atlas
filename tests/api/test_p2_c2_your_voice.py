"""P2-C2: Add writing rules to Your voice and refresh Your voice on demand."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from atlas import paths
from tests.api.google_accounts import connect_google
from tests.api.rpc import Rpc
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.google_data import Mail
from tests.fakes.side_calls import is_your_voice_call, your_voice_reply
from tests.waits import until

ACCOUNT = "rowan@example.com"
SENT = Mail(
    "t-1",
    "Rowan <rowan@example.com>",
    "Re: Pricing",
    text="Hi Sam,\n\nHappy to chat Thursday.\n\nBest,\nRowan",
)


@pytest.fixture
def learns_your_voice() -> bool:
    return True


def test_add_voice_rule_persists_across_on_demand_refresh(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, fake_openai: FakeOpenAI
) -> None:
    # No mail connected yet -> refresh_voice reports no_mail.
    before_mail = rpc.call("memory.refresh_voice", {"request_key": "voice-no-mail"})
    assert before_mail == {"status": "no_mail"}

    # User adds a custom writing rule even before any mail was read.
    added = rpc.call(
        "memory.add_line",
        {"file": "voice", "text": "Never use exclamation marks.", "request_key": "voice-add-1"},
    )
    assert added == {"added": True}
    dup = rpc.call(
        "memory.add_line",
        {"file": "voice", "text": "never use exclamation marks.", "request_key": "voice-add-2"},
    )
    assert dup == {"added": False}
    files = rpc.call("memory.files", {})
    assert "Never use exclamation marks." in files["voice"]["lines"]

    # Connect mail so initial voice learning runs, then trigger an immediate on-demand refresh.
    fake_google.mailbox(ACCOUNT).add(SENT)
    fake_openai.reply(your_voice_reply("Signs off with Best."), when=is_your_voice_call)
    connect_google(rpc, browser, fake_google, ACCOUNT)
    until(
        lambda: (
            len([r for r in fake_openai.side_requests if is_your_voice_call(r)]) == 1
            and "Signs off with Best." in paths.your_voice_file().read_text()
        )
    )
    assert "Never use exclamation marks." in paths.your_voice_file().read_text()

    # On-demand refresh bypasses the 30-day freshness gate and preserves the user rule.
    fake_openai.reply(your_voice_reply("Writes crisp two-line replies."), when=is_your_voice_call)
    refreshed = rpc.call("memory.refresh_voice", {"request_key": "voice-refresh-now"})
    assert refreshed == {"status": "started"}
    until(
        lambda: (
            len([r for r in fake_openai.side_requests if is_your_voice_call(r)]) == 2
            and "Writes crisp two-line replies." in paths.your_voice_file().read_text()
        )
    )
    text = paths.your_voice_file().read_text()
    assert "Writes crisp two-line replies." in text
    assert "Never use exclamation marks." in text
