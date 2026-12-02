"""A work card that brought no result card of its own, only a draft for the user's yes, reads
the tag of that draft, never the Answer its row holds until Atlas chooses one (ESO-289)."""

import time

from fastapi.testclient import TestClient

from tests.api.google_accounts import connect_google
from tests.api.rpc import Rpc
from tests.api.test_atlas_card_contract import routine_run
from tests.api.test_financial_engine import financial_call
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.waits import HANG_GUARD

ACCOUNT = "owner@azalea.test"
BODY = "Order azalea-4 offers a fee of 90 USD if accepted."


def test_a_work_card_with_only_a_draft_reads_the_drafts_tag(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, fake_openai: FakeOpenAI
) -> None:
    connect_google(rpc, browser, fake_google, ACCOUNT)
    fake_openai.reply(
        ToolCall(
            "CallDynamicTool",
            {
                "namespace": "atlas",
                "toolName": "DraftExternalMessage",
                "arguments": {
                    "platform": "email",
                    "account": ACCOUNT,
                    "to": ["client@azalea.test"],
                    "subject": "Order azalea-4",
                    "body": BODY,
                },
            },
        )
    )
    fake_openai.reply("The reply waits on the user's Send.")
    fake_openai.reply(
        ToolCall(
            "SubmitFinancialFindings",
            {
                "category": "grow",
                "reason": "An additional fee is available if the order succeeds.",
                "goal": "Complete order azalea-4",
                "success_condition": "The customer accepts completed work.",
                "identity": {"resource": "azalea-4", "scope": "order fee"},
                "evidence": [{"source": "card", "quote": BODY}],
                "amount": {"unit_amount": "90", "currency": "USD"},
            },
        ),
        isolated=True,
        when=financial_call,
    )

    task = routine_run(rpc)
    deadline = time.monotonic() + HANG_GUARD
    while True:
        drafts = rpc.call("approval.list")["cards"]
        if drafts and drafts[0]["financial"] and drafts[0]["financial"]["status"] == "assessed":
            break
        assert time.monotonic() < deadline, drafts
        time.sleep(0.02)

    work = rpc.call("execution.get", {"task_id": task})["card"]
    assert work["communication"] is None, "no result card of its own"
    assert drafts[0]["execution_id"] == task
    assert (work["category"], work["category_reason"]) == (
        "grow",
        "An additional fee is available if the order succeeds.",
    )
