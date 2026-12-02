"""Connection assessment separates quiet empty reads, useful evidence and real failures."""

from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.api.google_accounts import connect_google
from tests.api.model_calls import wait_calls
from tests.api.open_item_cards import an_open_item
from tests.api.rpc import Rpc
from tests.api.test_proactive_stuck_cards import stuck_card
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall
from tests.fakes.google_data import Mail


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"observe_sources": True}


def test_empty_assessment_tells_the_model_to_stay_quiet_without_unrelated_financial_searches(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
) -> None:
    fake_openai.reply("No useful work surfaced in the current source reads.")
    connect_google(rpc, browser, fake_google, "rep@acme.com")
    wait_calls(rpc, fake_openai, 1)
    sent = str(fake_openai.requests[0]["input"])
    assert "Keep ordinary empty assessment quiet." in sent
    assert "Limited history alone is not a blocker" in sent
    assert "balance, earnings, holding period" not in sent
    assert rpc.call("execution.list")["cards"] == []
    assert rpc.call("session.list")["sessions"] == []
    assert fake_google.gmail_reads("rep@acme.com")
    assert fake_google.sent("rep@acme.com") == []


def test_an_assessment_stays_on_the_new_app_never_asks_and_finishes(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
) -> None:
    """Linear's Connection assessments on 2026-10-22 ran 90 steps through Mac files, skills and
    the web, and one asked a question and waited six hours."""
    fake_openai.reply("Nothing in the new account needs the user now.")
    connect_google(rpc, browser, fake_google, "rep@acme.com")
    wait_calls(rpc, fake_openai, 1)
    request = fake_openai.requests[0]
    sent = str(request["input"])
    offered = {tool.get("name", "") for tool in request.get("tools", [])}
    assert "Mainly look at this account" in sent
    assert "add it to Open items once" in sent
    assert "finish" in sent.lower()
    assert not offered & {"AskUserQuestion", "RequestTakeOver", "Task"}
    assert "use askuserquestion" not in str(request).lower()


def test_initial_assessment_can_still_publish_useful_work_from_actual_source_evidence(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    words = "The customer sent the signed PO. Prepare the invoice for review."
    fake_google.mailbox("rep@acme.com").add(
        Mail(
            "signed-po",
            sender="buyer@customer.com",
            subject="Signed pilot PO",
            text=words,
            received=int(clock().timestamp() * 1000),
        )
    )
    item = an_open_item("pilot-invoice", "Invoice the customer's signed pilot PO.")
    fake_openai.reply(
        ToolCall(
            "PublishResultCard",
            {
                "title": "Customer PO arrived",
                "text": "The signed pilot PO arrived; prepare the invoice for review.",
                "category": "grow",
                "reason": "The signed PO advances a supported customer opportunity.",
                "evidence": [words],
                "open_item": item,
            },
        )
    )
    connect_google(rpc, browser, fake_google, "rep@acme.com")
    wait_calls(rpc, fake_openai, 1)
    [card] = rpc.call("execution.list")["cards"]
    assert card["origin"]["kind"] == "connection"
    assert card["category"] == "grow" and card["evidence"] == [words]
    assert words in str(fake_openai.requests[0]["input"])
    assert fake_google.sent("rep@acme.com") == []


@pytest.mark.parametrize("late", [0, 6], ids=["on time", "late"])
def test_initial_assessment_still_surfaces_a_concrete_source_access_failure(
    late: float,
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
) -> None:
    """Late: the assessment reaches the model after the 5 s this test once waited for it
    (2026-11-08, six workers)."""
    fake_openai.late(late, when=lambda body: "Mainly look at this account" in str(body["input"]))
    hold = Hold()
    fake_openai.reply(hold, ToolCall("SearchEmailThreads", {"query": "in:anywhere"}))
    item = an_open_item("mailbox-assessment", "Finish the first look at the new mailbox.")
    fake_openai.reply(
        ToolCall(
            "PublishResultCard",
            {
                "open_item": item,
                "title": "Mailbox access needs attention",
                "text": "The current mailbox search was refused. Restore access before assessment.",
                "category": "answer",
                "reason": "An actual current read was refused, rather than returning no records.",
                "stuck_reason": "The mailbox search was refused; current coverage is unavailable.",
                "stuck_fix": "try_again",
            },
        )
    )
    connect_google(rpc, browser, fake_google, "rep@acme.com")
    hold.wait_reached()
    try:
        fake_google.refuse_gmail("rep@acme.com", 403)
    finally:
        hold.release()
    card = stuck_card(rpc)
    assert card["origin"]["kind"] == "connection"
    assert card["needs_you"]
    assert "mailbox search was refused" in card["stuck_reason"]
    assert "error" in str(fake_openai.requests[-1]["input"])
