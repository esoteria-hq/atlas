"""Ramp's changes on Finance cards: a memo on a transaction and a reimbursement submitted, each
proposed showing the record as Ramp reads it now and made once on Approve after reading it again;
a reimbursement submitted meanwhile stops its card. An ask off Atlas's Ramp list (a bill, a fund,
the Agent Card's numbers) or one to move money is refused before Ramp hears of it
(docs/adr/2026-10-12-every-finance-change-waits-for-a-finance-card.md)."""

from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.api.finance_chat import connect, run_tool, switch_finance
from tests.api.rpc import Rpc
from tests.api.slack_cards import card_of, decide, updates_until_settled
from tests.fakes.fake_finance_mcp import FinanceUser
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.fake_ramp import FakeRamp

type Json = dict[str, Any]

PRIYA = FinanceUser("ru-priya", "priya@acme.com", "Priya", "Rao", "biz-acme")
DINNER: Json = {
    "id": "tx-1",
    "merchant_name": "Nobu Malibu",
    "amount_cents": 18450,
    "amount_decimal": "184.50",
    "currency": "USD",
    "memo": None,
    "created_at": "2026-10-11T19:00:00Z",
}
UBER: Json = {
    "uuid": "re-1",
    "merchant_name": "Uber",
    "amount": 42.5,
    "currency": "USD",
    "transaction_date": "2026-10-10",
    "status": "DRAFT",
    "memo": "Ride to Acme",
}
LYFT: Json = {**UBER, "uuid": "re-2", "merchant_name": "Lyft", "amount": 18}
WRITES = ("ramp_edit_transaction", "ramp_submit_reimbursement")


def connected(rpc: Rpc, browser: TestClient, fake_ramp: FakeRamp) -> None:
    switch_finance(ramp=True)
    connect(rpc, browser, fake_ramp, PRIYA)
    fake_ramp.answer("ramp_get_full_transaction_metadata", DINNER)
    fake_ramp.answer("ramp_get_reimbursements", {"reimbursements": [LYFT, UBER]})


def propose(fake_openai: FakeOpenAI, rpc: Rpc, action: str, arguments: Json) -> list[Json]:
    """A chat run in which the model proposes one Ramp change; the run's events."""
    fake_openai.reply(
        ToolCall(
            "ProposeFinanceChange",
            {"app": "ramp", "action": action, "arguments": arguments},
            call_id="call-1",
        )
    )
    fake_openai.reply("It's waiting for your approval.")
    session_id = rpc.call("session.create")["session_id"]
    return rpc.submit(session_id, "Sort out my Ramp")


def asked(fake_ramp: FakeRamp, since: int) -> list[tuple[str, Json]]:
    """Each tool Ramp was asked for from call `since` on, less the rationale every call carries."""
    return [
        (tool, {k: v for k, v in arguments.items() if k != "rationale"})
        for tool, arguments, _ in fake_ramp.tool_calls[since:]
    ]


def writes(fake_ramp: FakeRamp) -> list[str]:
    return [tool for tool, _, _ in fake_ramp.tool_calls if tool in WRITES]


def test_a_memo_on_a_ramp_transaction_waits_on_a_card_then_is_set_once_on_approve(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_ramp: FakeRamp
) -> None:
    connected(rpc, browser, fake_ramp)

    card = card_of(
        propose(fake_openai, rpc, "memo_set", {"transaction_id": "tx-1", "memo": "Lunch, Acme"})
    )
    proposed = len(fake_ramp.tool_calls)
    answered = decide(rpc, card, "approve")
    updates = updates_until_settled(rpc)

    assert (card["kind"], card["status"], card["account"]) == (
        "finance.write",
        "pending",
        "priya@acme.com",
    )
    assert card["summary"] == "Set the memo on Nobu Malibu, $184.50 on 2026-10-11"
    assert card["finance"] == {
        "app": "Ramp",
        "action": "memo_set",
        "lines": [
            {"label": "Merchant", "value": "Nobu Malibu"},
            {"label": "Amount", "value": "$184.50"},
            {"label": "Date", "value": "2026-10-11"},
            {"label": "Memo now", "value": "None"},
            {"label": "New memo", "value": "Lunch, Acme"},
        ],
        "money": {"amount_minor": 18450, "currency": "USD", "display": "$184.50"},
        "warnings": [],
        "outcome": None,
    }
    assert asked(fake_ramp, 1)[:1] == [("ramp_get_full_transaction_metadata", {"id": "tx-1"})]
    assert answered["status"] == "sending"
    assert [update["status"] for update in updates] == ["sending", "sent"]
    assert updates[-1]["finance"]["outcome"] == "Ramp made the change."
    assert asked(fake_ramp, proposed) == [
        ("ramp_get_full_transaction_metadata", {"id": "tx-1"}),
        (
            "ramp_edit_transaction",
            {"transaction_uuid": "tx-1", "memo": "Lunch, Acme", "user_submitted_fields": ["memo"]},
        ),
    ]
    assert writes(fake_ramp) == ["ramp_edit_transaction"]


def test_submitting_a_ramp_reimbursement_waits_on_a_card_then_submits_it_once(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_ramp: FakeRamp
) -> None:
    connected(rpc, browser, fake_ramp)

    card = card_of(propose(fake_openai, rpc, "reimbursement_submit", {"reimbursement_id": "re-1"}))
    proposed = len(fake_ramp.tool_calls)
    decide(rpc, card, "approve")
    updates = updates_until_settled(rpc)

    assert card["summary"] == "Submit the reimbursement for Uber, $42.50 on 2026-10-10"
    assert card["finance"]["lines"] == [
        {"label": "Merchant", "value": "Uber"},
        {"label": "Amount", "value": "$42.50"},
        {"label": "Date", "value": "2026-10-10"},
        {"label": "Status", "value": "DRAFT"},
        {"label": "Memo", "value": "Ride to Acme"},
    ]
    assert card["finance"]["money"]["display"] == "$42.50"
    assert card["finance"]["warnings"] == []
    reading = (
        "ramp_get_reimbursements",
        {"reimbursements_to_retrieve": "my_reimbursements", "reimbursement_uuids": ["re-1"]},
    )
    assert [update["status"] for update in updates] == ["sending", "sent"]
    assert asked(fake_ramp, proposed) == [
        reading,
        ("ramp_submit_reimbursement", {"reimbursement_uuid": "re-1"}),
    ]
    assert writes(fake_ramp) == ["ramp_submit_reimbursement"]


def test_a_reimbursement_submitted_meanwhile_stops_its_card(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_ramp: FakeRamp
) -> None:
    connected(rpc, browser, fake_ramp)
    card = card_of(propose(fake_openai, rpc, "reimbursement_submit", {"reimbursement_id": "re-1"}))
    fake_ramp.answer("ramp_get_reimbursements", {"reimbursements": [{**UBER, "status": "PENDING"}]})

    decide(rpc, card, "approve")
    settled = updates_until_settled(rpc)[-1]

    assert (settled["status"], settled["problem"]) == (
        "failed",
        "In Ramp, its status changed after the card was made, so nothing was changed. Ask Atlas"
        " for a new card.",
    )
    assert writes(fake_ramp) == []


OFF_THE_LIST = (
    "{} has no action {}, and Atlas never calls anything off its list. Find one with"
    " ListFinanceActions."
)


@pytest.mark.parametrize(
    ("tool", "action", "refusal"),
    [
        ("ProposeFinanceChange", "bill_create", OFF_THE_LIST.format("Ramp", "bill_create")),
        ("ProposeFinanceChange", "fund_request", OFF_THE_LIST.format("Ramp", "fund_request")),
        (
            "ProposeFinanceChange",
            "pay_bill",
            "Atlas never moves money between bank accounts, whatever the ask: do it in Ramp.",
        ),
        ("RunFinanceRead", "agent_card_creds", OFF_THE_LIST.format("Ramp", "agent_card_creds")),
        (
            "RunFinanceRead",
            "ramp_get_agent_card_creds",
            OFF_THE_LIST.format("Ramp", "ramp_get_agent_card_creds"),
        ),
    ],
)
def test_an_ask_off_atlas_ramp_list_or_to_move_money_is_refused_before_ramp_hears_of_it(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_ramp: FakeRamp,
    tool: str,
    action: str,
    refusal: str,
) -> None:
    connected(rpc, browser, fake_ramp)
    before = len(fake_ramp.requests)

    result, step = run_tool(
        fake_openai, rpc, tool, {"app": "ramp", "action": action, "arguments": {"amount": "45.00"}}
    )

    assert result["error"] == refusal
    assert step["ok"] is False
    assert len(fake_ramp.requests) == before
    assert rpc.call("approval.list")["cards"] == []
