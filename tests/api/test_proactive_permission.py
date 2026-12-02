"""Work Atlas starts itself waits for the rep's click on every external effect it prepares."""

import time
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas.integrations.tavily import KEY_NAME
from tests.api.google_accounts import connect_google
from tests.api.review_assertions import assert_prepared_reviews
from tests.api.rpc import Rpc, RpcError
from tests.api.tool_runs import tool_output
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.fake_tavily import KEY, FakeTavily
from tests.waits import HANG_GUARD


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"observe_sources": True}


def test_a_connection_review_cannot_send_sales_email_without_the_reps_click(
    rpc: Rpc,
    browser: TestClient,
    fake_openai: FakeOpenAI,
    fake_google: FakeGoogle,
) -> None:
    mailbox = "rep@acme.com"
    fake_openai.reply(
        ToolCall(
            "email_send",
            {
                "account": mailbox,
                "to": ["priya@acme.com"],
                "subject": "Pricing",
                "body": "Here is the pricing we discussed.",
            },
            call_id="send",
        )
    )
    fake_openai.reply("Prepared the follow-up for review.")
    connect_google(rpc, browser, fake_google, mailbox)
    deadline = time.monotonic() + HANG_GUARD
    while not rpc.call("approval.list")["cards"]:
        assert time.monotonic() < deadline
        time.sleep(0.02)
    [card] = rpc.call("approval.list")["cards"]
    assert card["kind"] == "email.send"
    assert fake_google.sent(mailbox) == []


def test_a_connection_reviews_send_goes_once_on_the_reps_click_inside_its_card(
    rpc: Rpc,
    browser: TestClient,
    fake_openai: FakeOpenAI,
    fake_google: FakeGoogle,
) -> None:
    mailbox = "rep@acme.com"
    fake_openai.reply(
        ToolCall(
            "email_send",
            {
                "account": mailbox,
                "to": ["priya@acme.com"],
                "subject": "Pricing",
                "body": "Here is the pricing we discussed.",
            },
            call_id="send",
        )
    )
    fake_openai.reply("Prepared the follow-up for review.")
    connect_google(rpc, browser, fake_google, mailbox)
    deadline = time.monotonic() + HANG_GUARD
    while not (cards := rpc.call("execution.list")["cards"]) or not cards[0]["reviews"]:
        assert time.monotonic() < deadline
        time.sleep(0.02)
    [draft] = rpc.call("approval.list")["cards"]
    assert cards[0]["origin"]["kind"] == "connection"
    assert_prepared_reviews(cards[0]["reviews"], [draft])
    assert fake_google.sent(mailbox) == []
    fake_openai.reply("Sent the pricing follow-up.")
    rpc.call("approval.decide", {"approval_id": draft["id"], "decision": "approve"})
    with pytest.raises(RpcError):
        rpc.call("approval.decide", {"approval_id": draft["id"], "decision": "approve"})
    deadline = time.monotonic() + HANG_GUARD
    while len(fake_google.sent(mailbox)) < 1:
        assert time.monotonic() < deadline
        time.sleep(0.02)
    card = rpc.call("execution.get", {"task_id": cards[0]["id"]})["card"]
    assert [review["id"] for review in card["reviews"]] == [draft["id"]]
    assert len(fake_google.sent(mailbox)) == 1


def test_a_connection_review_saves_a_private_draft_without_a_review_card(
    rpc: Rpc,
    browser: TestClient,
    fake_openai: FakeOpenAI,
    fake_google: FakeGoogle,
) -> None:
    mailbox = "rep@acme.com"
    fake_openai.reply(
        ToolCall(
            "SaveEmailDraft",
            {
                "account": mailbox,
                "to": ["priya@acme.com"],
                "subject": "Pricing",
                "body": "Here is the pricing we discussed.",
            },
        )
    )
    fake_openai.reply("Saved the follow-up to your drafts.")
    connect_google(rpc, browser, fake_google, mailbox)
    deadline = time.monotonic() + HANG_GUARD
    while not fake_google.drafts(mailbox):
        assert time.monotonic() < deadline
        time.sleep(0.02)
    assert rpc.call("approval.list")["cards"] == []
    assert fake_google.sent(mailbox) == []


def test_a_connection_review_reads_a_web_page_without_asking_the_user(
    rpc: Rpc,
    browser: TestClient,
    fake_openai: FakeOpenAI,
    fake_google: FakeGoogle,
    fake_tavily: FakeTavily,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(KEY_NAME, KEY)
    fake_tavily.page("https://acme.com/pricing", "Team: $40 a seat")
    fake_openai.reply(
        ToolCall("WebFetch", {"urls": ["https://acme.com/pricing"]}, call_id="pricing")
    )
    fake_openai.reply("Read the current pricing page privately.")
    connect_google(rpc, browser, fake_google, "rep@acme.com")
    # The page is fetched before its result is stored, so wait for the result itself.
    deadline = time.monotonic() + HANG_GUARD
    while True:
        try:
            output = tool_output(fake_openai, "pricing")
            break
        except StopIteration:
            assert time.monotonic() < deadline
            time.sleep(0.02)
    assert any(r.path == "/extract" for r in fake_tavily.requests)
    [page] = output["pages"]
    assert page["url"] == "https://acme.com/pricing"
    assert page["text"] == "Team: $40 a seat"
    assert rpc.call("approval.list")["cards"] == []
