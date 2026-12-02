"""Forget everything over /ws and a card's worth research: the research read an email and was
handed the user's memory, and quoted both in the benefit it found and the money it recorded.
Afterwards no table holds those words, while the kept card's worth, its "How?" and the month's
money read as before, and researching the card again from what is left counts nothing twice
(.scratch/atlas-memory/issues/18-forget-everything-leaves-card-worth-research.md)."""

import time
from contextlib import closing
from typing import Any

from fastapi.testclient import TestClient

from atlas.memory.store import MemoryStore
from atlas.store import coordinator_reports
from atlas.store.db import connect
from tests.api.atlas_card_results import settled
from tests.api.google_accounts import connect_google
from tests.api.rpc import Rpc
from tests.api.table_scan import rows_holding
from tests.api.test_atlas_card_contract import routine_run
from tests.api.test_financial_engine import assessed, financial_call
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.google_data import Mail
from tests.waits import HANG_GUARD

ACCOUNT = "owner@cedar.test"
# What the email the research read said, and a line of the user's memory it was handed.
SIGNED = "Signed off by Wren Okafor at the Cedar dock"
RECEIPT = (
    f"Order cedar-19 pays 1000 USD; direct costs 100 USD. Delivery A earned 400 USD. {SIGNED}."
)
PROFILE = "Runs the Cedar account from the Leeds office"


def _assessment(source: str, *, remembered: bool) -> dict[str, Any]:
    """The benefit found from the email the call `source` read: 900 USD to grow, 400 of it
    earned, and, while the memory holds `PROFILE`, shown because of it."""
    return {
        "category": "grow",
        "reason": "The accepted delivery earns part of the additional fee.",
        "goal": "Complete order cedar-19",
        "success_condition": "Accepted delivery earns its allocated fee.",
        "identity": {"source": source, "resource": "cedar-19", "scope": "order fee"},
        "evidence": [{"source": source, "quote": RECEIPT}],
        "amount": {"unit_amount": "1000", "direct_cost": "100", "currency": "USD"},
        "relevance": {"evidence": [{"source": "profile", "quote": PROFILE}] if remembered else []},
        "realizations": [
            {
                "event_id": "delivery-A-accepted",
                "allocation": "Delivery A",
                "amount_cents": 40000,
                "effective_at": 1791532800.0,
                "stage": "earned",
                "evidence": [{"source": source, "quote": RECEIPT}],
            }
        ],
    }


def _research(fake_openai: FakeOpenAI, source: str, *, remembered: bool = True) -> None:
    """The worth research finds the email, reads it as the call `source` and assesses it
    (`_assessment`)."""
    find = ToolCall("SearchEmailThreads", {"words": "cedar-19"}, call_id=f"find-{source}")
    fake_openai.reply(find, isolated=True, when=financial_call)
    fake_openai.reply(
        ToolCall(
            "ReadEmailThread", {"account": ACCOUNT, "thread_id": "cedar-thread"}, call_id=source
        ),
        isolated=True,
        when=financial_call,
    )
    fake_openai.reply(
        ToolCall("SubmitFinancialFindings", _assessment(source, remembered=remembered)),
        isolated=True,
        when=financial_call,
    )


def _holding() -> dict[str, dict[str, int]]:
    with closing(connect()) as database:
        return {words: rows_holding(database, words) for words in (SIGNED, PROFILE)}


def _money(rpc: Rpc) -> dict[str, Any]:
    """The month's money as Home shows it: In play, Realized and each benefit's figures."""
    summary = rpc.call("financial.summary")
    figures = ("category", "currency", "amount_cents", "aggregate_cents", "remaining_cents")
    return {
        "in_play": summary["in_play"],
        "realized": summary["realized"],
        "benefits": [
            {**{figure: o[figure] for figure in figures}, "realized_cents": o["realized_cents"]}
            for o in summary["outcomes"]
        ],
    }


def test_forget_everything_leaves_no_word_worth_research_read_and_keeps_the_cards_worth(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, fake_openai: FakeOpenAI
) -> None:
    MemoryStore().add("user", PROFILE)
    connect_google(rpc, browser, fake_google, ACCOUNT)
    fake_google.mailbox(ACCOUNT).add(
        Mail("cedar-thread", "Cedar <billing@cedar.test>", "Order cedar-19", text=RECEIPT)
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
    _research(fake_openai, "order")
    task = routine_run(rpc)
    settled(rpc, task)
    before = assessed(rpc, task, fake_openai)["financial"]
    money = _money(rpc)
    assert money["in_play"] == [{"book": "grow", "currency": "USD", "amount_cents": 50000}]
    assert money["realized"] == [{"book": "grow", "currency": "USD", "amount_cents": 40000}]
    assert [b["amount_cents"] for b in money["benefits"]] == [90000]
    [quoted] = before["assessment"]["sources"]
    assert quoted.endswith(": " + RECEIPT)
    assert before["history"][0]["evidence"] == [RECEIPT]
    with closing(connect()) as database:
        coordinator_reports.decide(database, task, "show", PROFILE, now=1)
        database.commit()
    assert all(_holding().values()), _holding()

    # The memory is gone, which checks no card's money again
    # (docs/adr/2026-11-04-money-checks-rerun-only-on-a-real-change.md).
    rpc.call("rep.forget")

    assert _holding() == {SIGNED: {}, PROFILE: {}}
    after = rpc.call("execution.get", {"task_id": task})["card"]["financial"]
    assert (after["category"], after["amount_cents"], after["currency"]) == ("grow", 90000, "USD")
    assert after["remaining_cents"] == 50000
    # "How?" still says how it was worked out and where its figure came from, without the words.
    explained = after["assessment"]
    label = quoted.removesuffix(": " + RECEIPT)
    assert ACCOUNT in label
    assert explained["sources"] == [label]
    assert explained["goal"] == "Complete order cedar-19"
    assert explained["calculation"] == before["assessment"]["calculation"]
    assert [(h["stage"], h["amount_cents"], h["evidence"]) for h in after["history"]] == [
        ("earned", 40000, [])
    ]
    assert _money(rpc) == money

    # Researched again from the email itself once a real change re-checks it (as an admitted
    # change to the thread would), the money it already recorded counts once.
    _research(fake_openai, "order-again", remembered=False)
    with closing(connect()) as database:
        database.execute(
            "UPDATE financial_cards SET revision=revision+1,state='pending' WHERE card_key=?",
            ("execution:" + task,),
        )
        database.commit()
    deadline = time.monotonic() + HANG_GUARD
    while (view := rpc.call("execution.get", {"task_id": task})["card"]["financial"])[
        "status"
    ] != "assessed" or view["assessed_revision"] == before["assessed_revision"]:
        assert time.monotonic() < deadline, view
        time.sleep(0.05)
    assert (view["category"], view["amount_cents"]) == ("grow", 90000)
    assert _money(rpc) == money
