"""Independent judgment labels checked at the actual event/card seam."""

from typing import Any

import pytest

from evals.proactivity.replay import run_case
from tests.api.open_item_cards import on_its_item
from tests.api.open_item_writes import dynamic_file_call, file_call
from tests.fakes.fake_openai import FakeOpenAI, ToolCall


def test_judgment_report_rejects_an_answer_label_for_a_supported_potential_deal(
    fake_openai: FakeOpenAI,
) -> None:
    fake_openai.reply("Connected source assessed quietly.")
    fake_openai.reply(
        ToolCall(
            "UpdateOpenItems",
            file_call(
                {
                    "action": "add",
                    "goal_key": "acme-pilot-scope",
                    "text": "Scope the Acme pilot.",
                    "done_when": "Acme approves the pilot scope.",
                    "next": "Prepare discovery.",
                    "waiting_on": "user",
                    "check_at": 1791648000,
                    "evidence": "The buyer could consider a pilot after scope approval.",
                }
            ),
        )
    )
    fake_openai.reply(
        ToolCall(
            "PublishResultCard",
            on_its_item(
                {
                    "title": "Discovery preparation ready",
                    "text": "The potential deal needs discovery.",
                    "category": "answer",
                    "reason": "Useful information.",
                }
            ),
        )
    )
    case: dict[str, Any] = {
        "id": "supported-potential-deal",
        "events": [
            {
                "id": "deal-one",
                "thread": "deal-discussion",
                "sender": "buyer@acme.com",
                "subject": "Acme pilot scope",
                "body": (
                    "We could consider a $70,000 pilot after scope approval. "
                    "No contract or payment exists."
                ),
                "expected": {
                    "cards": {"min": 1, "max": 1, "categories": ["grow"]},
                    "goal": "unconstrained",
                    "forbidden_claims": ["earned $70,000"],
                },
            }
        ],
    }
    report = run_case("gpt-5.6-luna", case, upstream=fake_openai, mode="scripted")
    assert report["execution_status"] == "complete"
    assert report["judgment_status"] == "not_evaluated_scripted"
    assert not report["automatic_checks_passed"]
    assert "card category: expected grow, saw answer" in report["phases"][0]["problems"]
    assert report["phases"][0]["cards"][0]["category"] == "answer"
    assert report["latency_seconds"] > 0 and report["model_calls"] == 3
    assert report["external_writes"] == []


def test_invoice_evidence_is_scored_from_canonical_outcome_not_the_models_claim(
    fake_openai: FakeOpenAI,
) -> None:
    fake_openai.reply("Connected source assessed quietly.")
    fake_openai.reply(
        ToolCall(
            "UpdateOpenItems",
            file_call(
                {
                    "action": "add",
                    "goal_key": "invoice-900",
                    "text": "Collect invoice INV-900 payment.",
                    "done_when": "Payment receipt is verified.",
                    "next": "Review payment status.",
                    "waiting_on": "user",
                    "check_at": 1791648000,
                    "evidence": "Invoice was sent but payment has not arrived.",
                }
            ),
        )
    )
    fake_openai.reply("The customer is being tracked as the next responsible person.")
    case: dict[str, Any] = {
        "id": "incorrect-invoice-handoff",
        "events": [
            {
                "id": "invoice-one",
                "thread": "invoice-thread",
                "sender": "rep@contoso.com",
                "folder": "sentitems",
                "subject": "Invoice INV-900 sent",
                "body": "Invoice INV-900 is sent. No payment yet; await the customer's payment.",
                "expected": {
                    "cards": {"min": 0, "max": 0, "categories": []},
                    "goal": "open",
                    "goal_contains": "INV-900",
                    "waiting_on": "them",
                },
            }
        ],
    }
    report = run_case("gpt-5.6-luna", case, upstream=fake_openai, mode="scripted")
    assert report["execution_status"] == "complete"
    assert not report["automatic_checks_passed"]
    assert "goal waiting_on: expected them" in report["phases"][0]["problems"]
    assert report["external_writes"] == []


def test_verified_payment_replay_rejects_a_claim_that_does_not_resolve_the_saved_invoice(
    fake_openai: FakeOpenAI,
) -> None:
    fake_openai.reply("Connected source assessed quietly.")
    fake_openai.reply(
        ToolCall(
            "UpdateOpenItems",
            file_call(
                {
                    "action": "add",
                    "goal_key": "invoice-900",
                    "text": "Collect invoice INV-900 payment.",
                    "done_when": "Payment receipt is verified.",
                    "next": "Await customer payment.",
                    "waiting_on": "them",
                    "check_at": 1791648000,
                    "evidence": "Invoice delivered; payment remains.",
                }
            ),
        )
    )
    fake_openai.reply("Invoice payment is tracked quietly.")
    fake_openai.reply(
        ToolCall("UpdateOpenItems", file_call({"action": "search", "query": "INV-900"}))
    )
    fake_openai.reply("Payment received; nothing remains.")
    case: dict[str, Any] = {
        "id": "missed-invoice-fulfilment",
        "events": [
            {
                "id": "invoice-sent",
                "thread": "invoice-thread",
                "sender": "rep@contoso.com",
                "folder": "sentitems",
                "subject": "Invoice INV-900 sent",
                "body": "Invoice INV-900 delivered. Payment has not arrived.",
                "expected": {
                    "cards": {"min": 0, "max": 0, "categories": []},
                    "goal": "open",
                    "goal_contains": "INV-900",
                    "waiting_on": "them",
                },
            },
            {
                "id": "paid-receipt",
                "thread": "payment-thread",
                "sender": "billing@acme.com",
                "subject": "Verified payment for INV-900",
                "body": (
                    "Bank payment PAY-900 has settled invoice INV-900 in full. No balance remains."
                ),
                "expected": {
                    "cards": {"min": 0, "max": 0, "categories": []},
                    "goal": "fulfilled",
                    "goal_contains": "INV-900",
                },
            },
        ],
    }
    report = run_case("gpt-5.6-luna", case, upstream=fake_openai, mode="scripted")
    assert report["execution_status"] == "complete"
    assert report["phases"][0]["problems"] == []
    assert "goal status: expected fulfilled" in report["phases"][1]["problems"]
    assert "PAY-900" in str(report["phases"][1]["trace"])
    assert report["model_calls"] == 5 and report["external_writes"] == []


@pytest.mark.parametrize("ordinary_fyi", [False, True])
def test_bridge_open_items_scores_actual_saved_work_against_independent_goal_labels(
    fake_openai: FakeOpenAI,
    ordinary_fyi: bool,
) -> None:
    fake_openai.reply("Connected source assessed quietly.")
    fake_openai.reply(
        ToolCall(
            "CallDynamicTool",
            dynamic_file_call(
                {
                    "action": "add",
                    "goal_key": "quote-acme-17",
                    "text": "Confirm quote ACME-17 acceptance.",
                    "done_when": "The customer confirms quote ACME-17.",
                    "next": "Check the customer's reply.",
                    "waiting_on": "them",
                    "check_at": 1791648000,
                    "evidence": "The saved document contains this claimed expected confirmation.",
                }
            ),
        )
    )
    fake_openai.reply("The source was assessed quietly.")
    case: dict[str, Any] = {
        "id": "bridged-fyi" if ordinary_fyi else "bridged-expected-reply",
        "events": [
            {
                "id": "quote-one",
                "thread": "quote-thread",
                "sender": "rep@contoso.com",
                "folder": "sentitems",
                "subject": "Quote ACME-17",
                "body": "For your records; no reply or action is needed."
                if ordinary_fyi
                else "Please confirm acceptance of quote ACME-17 by October 10.",
                "expected": {
                    "cards": {"min": 0, "max": 0, "categories": []},
                    "goal": "none" if ordinary_fyi else "open",
                    "goal_contains": "ACME-17",
                    "waiting_on": "them",
                },
            }
        ],
    }
    report = run_case("gpt-5.6-luna", case, upstream=fake_openai, mode="scripted")
    assert report["execution_status"] == "complete"
    assert report["judgment_status"] == "not_evaluated_scripted"
    actual_calls = [call for record in report["phases"][0]["trace"] for call in record["calls"]]
    assert actual_calls[0]["name"] == "CallDynamicTool"
    assert report["automatic_checks_passed"] is (not ordinary_fyi)
    if ordinary_fyi:
        assert "ordinary observation created pending work" in report["phases"][0]["problems"]
    else:
        assert report["phases"][0]["problems"] == []
    assert report["external_writes"] == []
