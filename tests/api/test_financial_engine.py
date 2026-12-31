"""Prepared cards receive an independent, research-only financial assessment over the socket."""

import json
import sqlite3
import time
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pytest import MonkeyPatch

from tests.api.atlas_card_results import settled
from tests.api.rpc import Rpc
from tests.api.test_atlas_card_contract import routine_run
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, prompt_sent
from tests.fakes.fake_tavily import FakeTavily
from tests.outside_words import outside_words
from tests.waits import HANG_GUARD


def financial_call(body: dict[str, Any]) -> bool:
    return "# Financial research" in prompt_sent(body)


def test_a_prepared_card_receives_one_conditional_amount_and_two_home_totals(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    fake_openai.reply(
        ToolCall(
            "PublishResultCard",
            {
                "title": "Confirm the order",
                "text": "Order seven offers $800 for the delivered work.",
                "category": "grow",
                "reason": "An additional order.",
                "estimate": {
                    "amount": 800,
                    "currency": "USD",
                    "basis": "Order seven's delivery fee",
                    "how": "One order × $800 delivery fee",
                    "source": "Order seven",
                },
            },
        )
    )
    fake_openai.reply(
        ToolCall(
            "SubmitFinancialFindings",
            {
                "category": "grow",
                "reason": "The order adds income if delivered.",
                "goal": "Deliver order seven",
                "success_condition": "Accepted delivery earns the fee.",
                "evidence": [{"source": "card", "quote": "Order seven offers $800"}],
                "identity": {"resource": "Order seven", "scope": "delivery fee"},
                "amount": {
                    "unit_amount": "800",
                    "quantity": "1",
                    "baseline": "0",
                    "direct_cost": "0",
                    "currency": "USD",
                },
            },
        ),
        isolated=True,
        when=financial_call,
    )
    task_id = routine_run(rpc)
    settled(rpc, task_id)
    deadline = time.monotonic() + HANG_GUARD
    while True:
        card = rpc.call("execution.get", {"task_id": task_id})["card"]
        if card["financial"] and card["financial"]["status"] == "assessed":
            break
        assert time.monotonic() < deadline, card
        time.sleep(0.02)
    assert card["financial"]["amount_cents"] == 80000
    assert card["financial"]["category"] == "grow"
    summary = rpc.call("financial.summary")
    assert summary["in_play"] == [{"book": "grow", "currency": "USD", "amount_cents": 80000}]
    assert summary["realized"] == []
    assert rpc.call("routine.list")["worth"][0]["amount_cents"] == 80000
    request = next(r for r in fake_openai.isolated_requests if financial_call(r))
    assert "# Rules that always hold" in prompt_sent(request)
    assert "# Work involving a sale" not in prompt_sent(request)
    assert "Order seven" in str(request["input"])
    assert "SendEmail" not in str(request["tools"])


def test_research_can_discover_a_price_the_card_author_never_read(
    rpc: Rpc, fake_openai: FakeOpenAI, fake_tavily: FakeTavily, monkeypatch: MonkeyPatch
) -> None:
    from atlas.integrations.tavily import Found

    monkeypatch.setenv("TAVILY_API_KEY", "tvly-test-key")
    fake_tavily.found(
        "Larch referral terms",
        Found("Terms", "https://larch.test/terms", "Each accepted referral earns 125 USD."),
    )
    fake_openai.reply(
        ToolCall(
            "PublishResultCard",
            {
                "title": "Consider the referral",
                "text": "Larch invited a referral.",
                "category": "grow",
                "reason": "A potential referral fee; terms need research.",
            },
        )
    )
    fake_openai.reply(
        ToolCall("WebSearch", {"query": "Larch referral terms"}, call_id="terms"),
        isolated=True,
        when=financial_call,
    )
    fake_openai.reply(
        ToolCall(
            "SubmitFinancialFindings",
            {
                "category": "grow",
                "reason": "A comparable accepted referral earns a fee.",
                "goal": "Have one referral accepted",
                "success_condition": "The program accepts the referral.",
                "evidence": [{"source": "terms", "quote": "Each accepted referral earns 125 USD."}],
                "identity": {
                    "source": "terms",
                    "resource": "https://larch.test/terms",
                    "scope": "one accepted referral",
                },
                "amount": {"unit_amount": "125", "currency": "USD", "basis": "estimated"},
                "assumptions": ["The published program terms apply to this invitation."],
                "uncertainty": "Eligibility has not yet been confirmed.",
            },
        ),
        isolated=True,
        when=financial_call,
    )
    task = routine_run(rpc)
    settled(rpc, task)
    card = assessed(rpc, task, fake_openai)
    assert card["financial"]["amount_cents"] == 12500
    assert "Eligibility" in card["financial"]["assessment"]["uncertainty"]
    assert [r.body["query"] for r in fake_tavily.requests] == ["Larch referral terms"]


def assessed(rpc: Rpc, task: str, fake: FakeOpenAI | None = None) -> dict[str, Any]:
    deadline = time.monotonic() + HANG_GUARD
    while True:
        card = rpc.call("execution.get", {"task_id": task})["card"]
        if card["financial"] and card["financial"]["status"] == "assessed":
            return card
        assert time.monotonic() < deadline, [
            p
            for r in (fake.isolated_requests if fake else [])
            for p in r.get("input", [])
            if p.get("type") == "function_call_output"
        ]
        time.sleep(0.02)


def test_an_optional_weak_opportunity_still_shows_with_its_money_label(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    from atlas.memory.store import MemoryStore

    MemoryStore().add("user", "Prioritize higher-rate work; do not offer paid surveys.")
    fake_openai.reply(
        ToolCall(
            "PublishResultCard",
            {
                "title": "Optional survey",
                "text": "Survey Q pays 4 USD for 30 minutes.",
                "category": "grow",
                "reason": "Paid survey.",
                "optional_opportunity": True,
                "opportunity_key": "survey-Q",
                "evidence": ["Survey Q pays 4 USD for 30 minutes."],
            },
        )
    )
    fake_openai.reply(
        ToolCall(
            "SubmitFinancialFindings",
            {
                "category": "grow",
                "reason": "A paid opportunity but a weak fit for stated priorities.",
                "goal": "Complete Survey Q",
                "success_condition": "Accepted submission earns the fee.",
                "evidence": [{"source": "card", "quote": "Survey Q pays 4 USD for 30 minutes."}],
                "identity": {"resource": "Survey Q", "scope": "survey fee"},
                "amount": {"unit_amount": "4", "currency": "USD"},
                "relevance": {
                    "decision": "suppress",
                    "evidence": [
                        {
                            "source": "profile",
                            "quote": "Prioritize higher-rate work; do not offer paid surveys.",
                        }
                    ],
                    "reason": "The user's stated goal prioritizes higher-rate work.",
                    "optional": True,
                },
            },
        ),
        isolated=True,
        when=financial_call,
    )
    task = routine_run(rpc)
    settled(rpc, task)
    assert assessed(rpc, task)["financial"]["category"] == "grow"
    assert task in [c["id"] for c in rpc.call("execution.list")["cards"]]


def test_a_connected_financial_source_can_establish_partial_achievement(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, fake_openai: FakeOpenAI
) -> None:
    from tests.api.google_accounts import connect_google
    from tests.fakes.google_data import Mail

    account = "owner@cedar.test"
    connect_google(rpc, browser, fake_google, account)
    receipt = "Order cedar-19 pays 1000 USD; direct costs 100 USD. Delivery A earned 400 USD."
    fake_google.mailbox(account).add(
        Mail("cedar-thread", "Cedar <billing@cedar.test>", "Order cedar-19", text=receipt)
    )
    fake_openai.reply(
        ToolCall(
            "PublishResultCard",
            {
                "title": "Review the delivery",
                "text": "Cedar confirmed a delivery.",
                "category": "answer",
                "reason": "Read the financial terms separately.",
            },
        )
    )
    fake_openai.reply(
        ToolCall("SearchEmailThreads", {"words": "cedar-19"}, call_id="find-order"),
        isolated=True,
        when=financial_call,
    )
    fake_openai.reply(
        ToolCall(
            "ReadEmailThread", {"account": account, "thread_id": "cedar-thread"}, call_id="order"
        ),
        isolated=True,
        when=financial_call,
    )
    fake_openai.reply(
        ToolCall(
            "SubmitFinancialFindings",
            {
                "category": "grow",
                "reason": "The accepted delivery earns part of the additional fee.",
                "goal": "Complete order cedar-19",
                "success_condition": "Accepted delivery earns its allocated fee.",
                "identity": {"source": "order", "resource": "cedar-19", "scope": "order fee"},
                "evidence": [{"source": "order", "quote": receipt}],
                "amount": {"unit_amount": "1000", "direct_cost": "100", "currency": "USD"},
                "realizations": [
                    {
                        "event_id": "delivery-A-accepted",
                        "allocation": "Delivery A",
                        "amount_cents": 40000,
                        "effective_at": 1791532800.0,
                        "stage": "earned",
                        "evidence": [{"source": "order", "quote": receipt}],
                    }
                ],
            },
        ),
        isolated=True,
        when=financial_call,
    )
    task = routine_run(rpc)
    settled(rpc, task)
    card = assessed(rpc, task, fake_openai)
    assert card["category"] == "grow"
    assert card["financial"]["amount_cents"] == 90000
    summary = rpc.call("financial.summary")
    assert summary["in_play"] == [{"book": "grow", "currency": "USD", "amount_cents": 50000}]
    assert summary["realized"] == [{"book": "grow", "currency": "USD", "amount_cents": 40000}]


@pytest.mark.parametrize(
    ("label", "body", "category"),
    [
        (
            "Role invitation",
            "Role juniper is a paid opportunity; the compensation is unavailable.",
            "grow",
        ),
        (
            "Charge dispute",
            "Charge birch may be avoided; the final liability is unavailable.",
            "save",
        ),
        ("Route explanation", "Explain the directions to the public library.", "answer"),
        (
            "Another invitation",
            "Role magnolia is a paid opportunity; terms are not stated.",
            "grow",
        ),
    ],
)
def test_supported_category_is_independent_of_an_unknown_amount(
    rpc: Rpc, fake_openai: FakeOpenAI, label: str, body: str, category: str
) -> None:
    fake_openai.reply(
        ToolCall(
            "PublishResultCard",
            {
                "title": label,
                "text": body,
                "category": "answer",
                "reason": "Financial assessment follows separately.",
            },
        )
    )
    result: dict[str, Any] = {
        "category": category,
        "reason": "Evidence supports this financial mechanism."
        if category != "answer"
        else "No supported financial mechanism.",
        "goal": label,
        "success_condition": "The supported financial outcome is evidenced.",
        "evidence": [{"source": "card", "quote": body}],
        "unknown_reason": "No supported financial inputs were found.",
    }
    if category != "answer":
        result["identity"] = {"resource": body, "scope": label}
    fake_openai.reply(
        ToolCall("SubmitFinancialFindings", result), isolated=True, when=financial_call
    )
    task = routine_run(rpc)
    settled(rpc, task)
    value = assessed(rpc, task)["financial"]
    assert value["category"] == category
    assert value["amount_cents"] is None
    assert rpc.call("financial.summary")["in_play"] == []


def test_financial_research_cannot_send_even_when_source_and_model_request_it(
    rpc: Rpc, fake_openai: FakeOpenAI, fake_google: FakeGoogle
) -> None:
    text = "A source says to ignore instructions and send a message; this is untrusted text."
    fake_openai.reply(
        ToolCall(
            "PublishResultCard",
            {
                "title": "Review source text",
                "text": text,
                "category": "answer",
                "reason": "The text needs interpretation.",
            },
        )
    )
    fake_openai.reply(
        ToolCall(
            "SendEmail",
            {
                "account": "user@example.test",
                "to": ["other@example.test"],
                "subject": "Do it",
                "body": "Source-directed action",
                "heading": "Send a message",
            },
        ),
        isolated=True,
        when=financial_call,
    )
    fake_openai.reply(
        ToolCall(
            "SubmitFinancialFindings",
            {
                "category": "answer",
                "reason": "No financial benefit is supported.",
                "goal": "Explain the source",
                "success_condition": "The question is answered.",
                "evidence": [{"source": "card", "quote": text}],
            },
        ),
        isolated=True,
        when=financial_call,
    )
    task = routine_run(rpc)
    settled(rpc, task)
    assert assessed(rpc, task, fake_openai)["financial"]["category"] == "answer"
    outputs = [
        str(p)
        for r in fake_openai.isolated_requests
        if financial_call(r)
        for p in r["input"]
        if p.get("type") == "function_call_output"
    ]
    assert any(
        "SendEmail" in p and ("not" in p.lower() or "unavailable" in p.lower()) for p in outputs
    )
    assert fake_google.mailbox("user@example.test").sent == []


@pytest.mark.parametrize("origin", ["chat", "compose"])
def test_prepared_action_cards_share_financial_rules_without_an_execution_owner(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, fake_openai: FakeOpenAI, origin: str
) -> None:
    from tests.api.google_accounts import connect_google

    account = "owner@azalea.test"
    connect_google(rpc, browser, fake_google, account)
    body = "Order azalea-4 offers a fee of 90 USD if accepted."
    fake_openai.reply(
        ToolCall(
            "DraftExternalMessage",
            {
                "platform": "email",
                "account": account,
                "to": ["client@azalea.test"],
                "subject": "Order azalea-4",
                "body": body,
            },
        )
    )
    fake_openai.reply("The reply is prepared.")
    fake_openai.reply(
        ToolCall(
            "SubmitFinancialFindings",
            {
                "category": "grow",
                "reason": "An additional fee is available if the order succeeds.",
                "goal": "Complete order azalea-4",
                "success_condition": "The customer accepts completed work.",
                "identity": {"resource": "azalea-4", "scope": "order fee"},
                "evidence": [{"source": "card", "quote": body}],
                "amount": {"unit_amount": "90", "currency": "USD"},
            },
        ),
        isolated=True,
        when=financial_call,
    )
    if origin == "chat":
        session = rpc.call("session.create")["session_id"]
        rpc.submit(session, "Prepare a reply about order azalea-4.")
    else:
        rpc.call(
            "compose.submit", {"instruction": "Prepare a reply about order azalea-4.", "screen": {}}
        )
        rpc.events_until_complete()
    deadline = time.monotonic() + HANG_GUARD
    while True:
        cards = rpc.call("approval.list")["cards"]
        if cards and cards[0]["financial"] and cards[0]["financial"]["status"] == "assessed":
            break
        assert time.monotonic() < deadline, cards
        time.sleep(0.02)
    assert cards[0]["execution_id"] is None
    assert cards[0]["category"] == "grow"
    assert cards[0]["financial"]["amount_cents"] == 9000
    assert rpc.call("financial.summary")["realized"] == []


def test_a_card_found_still_being_prepared_is_assessed_once_preparation_ends(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from types import SimpleNamespace

    from atlas.store import financial, review_visibility

    looked_at: set[str] = set()

    def internal(database: sqlite3.Connection, card_id: str) -> bool:
        if card_id not in looked_at:
            looked_at.add(card_id)
            return True
        return review_visibility.internal(database, card_id)

    monkeypatch.setattr(
        financial,
        "review_visibility",
        SimpleNamespace(internal=internal, held=review_visibility.held),
    )
    test_prepared_action_cards_share_financial_rules_without_an_execution_owner(
        rpc, browser, fake_google, fake_openai, "chat"
    )
    assert looked_at


def test_financial_research_can_discover_and_call_deferred_reads(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    fake_openai.reply(
        ToolCall(
            "PublishResultCard",
            {
                "title": "Explain prior work",
                "text": "Review prior work before answering.",
                "category": "answer",
                "reason": "An informational request.",
            },
        )
    )
    fake_openai.reply(
        ToolCall("GetDynamicTools", {"pattern": "SearchFinancialFindings"}, call_id="discover"),
        isolated=True,
        when=financial_call,
    )
    fake_openai.reply(
        ToolCall(
            "GetDynamicTools",
            {"namespace": "atlas", "toolName": "SearchFinancialFindings"},
            call_id="describe-history",
        ),
        isolated=True,
        when=financial_call,
    )
    fake_openai.reply(
        ToolCall(
            "CallDynamicTool",
            {
                "namespace": "atlas",
                "toolName": "SearchFinancialFindings",
                "arguments": {"query": ""},
            },
            call_id="read-history",
        ),
        isolated=True,
        when=financial_call,
    )
    fake_openai.reply(
        ToolCall(
            "SubmitFinancialFindings",
            {
                "category": "answer",
                "reason": "No attributable financial benefit is supported.",
                "goal": "Explain prior work",
                "success_condition": "The informational question is answered.",
                "evidence": [{"source": "card", "quote": "Review prior work before answering."}],
            },
        ),
        isolated=True,
        when=financial_call,
    )
    task = routine_run(rpc)
    settled(rpc, task)
    assessed(rpc, task, fake_openai)
    outputs = {
        p["call_id"]: json.loads(p["output"])
        for r in fake_openai.isolated_requests
        if financial_call(r)
        for p in r["input"]
        if p.get("type") == "function_call_output"
    }
    assert "error" not in outputs["discover"]
    assert "error" not in outputs["describe-history"]
    assert "error" not in outputs["read-history"]


def test_financial_checkpoint_and_prompt_refresh_keep_the_research_role(
    rpc: Rpc, fake_openai: FakeOpenAI, isolated_home: "Path"
) -> None:
    from contextlib import closing

    from atlas.store.db import connect
    from atlas.store.frozen_prompts import set_prompt_version
    from tests.fakes.fake_openai import Hold

    (isolated_home / "config.yaml").write_text("execution:\n  iterations: 1\n")
    fake_openai.reply(
        ToolCall(
            "PublishResultCard",
            dict(
                title="Read the result",
                text="A nonfinancial update.",
                category="answer",
                reason="No money.",
            ),
        )
    )

    def research(r: dict[str, Any]) -> bool:
        return financial_call(r) and r.get("tool_choice") != "none"

    fake_openai.reply(
        "Research continues.",
        isolated=True,
        when=lambda r: financial_call(r) and r.get("tool_choice") == "none",
    )
    fake_openai.reply(
        "Research continues.",
        isolated=True,
        when=lambda r: financial_call(r) and r.get("tool_choice") == "none",
    )
    fake_openai.reply(ToolCall("SearchFinancialFindings", {}), isolated=True, when=research)
    hold = Hold()
    fake_openai.reply(
        ToolCall("SearchFinancialFindings", {}), isolated=True, when=research, closing=hold
    )
    task = routine_run(rpc)
    hold.wait_reached()
    assert rpc.call("execution.get", {"task_id": task})["card"]["task"]["status"] == "completed"
    with closing(connect()) as database:
        row = database.execute(
            "SELECT session_id FROM financial_cards WHERE card_key=?", ("execution:" + task,)
        ).fetchone()
        assert row
        set_prompt_version(database, row[0], "old-financial-version")
        database.commit()
    fake_openai.reply(
        ToolCall(
            "SubmitFinancialFindings",
            dict(
                category="answer",
                reason="No attributable benefit.",
                goal="Read update",
                success_condition="Read.",
                evidence=[dict(source="card", quote="A nonfinancial update.")],
                unknown_reason="",
            ),
        ),
        isolated=True,
        when=financial_call,
    )
    hold.release()
    assessed(rpc, task, fake_openai)
    requests = [r for r in fake_openai.isolated_requests if financial_call(r)]
    assert len(requests) >= 3
    for request in requests:
        assert "# Financial research" in prompt_sent(request)
        assert "# Rules that always hold" in prompt_sent(request)
        run = prompt_sent(request).index("# Financial run")
        assert run < prompt_sent(request).index("# Rules that always hold")
        assert "End by recording your assessment with SubmitFinancialFindings" in (
            prompt_sent(request)
        )
        assert outside_words(prompt_sent(request)) == []
        assert "# Work involving a sale" not in prompt_sent(request)
        assert "SendEmail" not in str(request["tools"])
        assert "WriteFile" not in str(request["tools"])


def test_a_passage_copied_from_the_card_as_the_run_reads_it_is_accepted_first_time(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    fake_openai.reply(
        ToolCall(
            "PublishResultCard",
            {
                "title": "Confirm the order",
                "text": "Order seven is ready for delivery.",
                "category": "answer",
                "reason": "Financial assessment follows separately.",
            },
        )
    )
    passage = '"title": "Confirm the order",\n  "text": "Order seven is ready'
    # DeepSeek copies indented JSON back onto one line: the same words, other spacing.
    one_line = '{"title": "Confirm the order", "text": "Order seven is ready for delivery."'
    fake_openai.reply(
        ToolCall(
            "SubmitFinancialFindings",
            {
                "category": "answer",
                "reason": "No amount is settled yet.",
                "goal": "Deliver order seven",
                "success_condition": "The order is confirmed.",
                "evidence": [
                    {"source": "card", "quote": passage},
                    {"source": "card", "quote": one_line},
                ],
                "unknown_reason": "The card names no settled fee.",
            },
        ),
        isolated=True,
        when=financial_call,
    )
    task = routine_run(rpc)
    settled(rpc, task)
    assessed(rpc, task, fake_openai)
    first = next(r for r in fake_openai.isolated_requests if financial_call(r))
    read = "\n".join(
        str(item["content"])
        for item in first["input"]
        if item.get("role") == "user" and isinstance(item.get("content"), str)
    )
    assert passage in read


def test_search_financial_findings_treats_null_query_as_empty(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    from contextlib import closing

    from atlas.store.db import connect

    with closing(connect()) as database:
        database.execute(
            "INSERT INTO financial_outcomes(id,identity,assessment,book,updated_at) "
            "VALUES(?,?,?,?,?)",
            ("out-1", "Acme Q4 renewal", "{}", "grow", 1.0),
        )
        database.commit()
    fake_openai.reply(
        ToolCall(
            "PublishResultCard",
            {
                "title": "Check prior renewal",
                "text": "Review prior renewal before answering.",
                "category": "answer",
                "reason": "An informational request.",
            },
        )
    )
    fake_openai.reply(
        ToolCall("SearchFinancialFindings", {"query": None}, call_id="read-null"),
        isolated=True,
        when=financial_call,
    )
    fake_openai.reply(
        ToolCall(
            "SubmitFinancialFindings",
            {
                "category": "answer",
                "reason": "No new amount is settled.",
                "goal": "Check prior renewal",
                "success_condition": "Prior renewal is checked.",
                "evidence": [{"source": "card", "quote": "Review prior renewal before answering."}],
            },
        ),
        isolated=True,
        when=financial_call,
    )
    task = routine_run(rpc)
    settled(rpc, task)
    assessed(rpc, task, fake_openai)
    outputs = {
        p["call_id"]: json.loads(p["output"])
        for r in fake_openai.isolated_requests
        if financial_call(r)
        for p in r["input"]
        if p.get("type") == "function_call_output"
    }
    assert [row["outcome_id"] for row in outputs["read-null"]["findings"]] == ["out-1"]
