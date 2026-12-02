"""Work that ran with no card says what allowed it (.scratch/approvals-auto-review/issues/07),
over /ws with a scripted reviewer: a send Auto Review let go under the user's rule names that
rule on its What Atlas did receipt, an action it allowed with no rule names Auto Review, an
account's Always allow names the account, and each is marked as having gone without a card, which
is what puts it in Home's Results. A blocked action waits on its card (Approvals, Needs you) and
is no result; once the user clicks or says yes, its receipt names that, and an Auto Review card's
Allow once is one receipt on the user's yes, never "you asked"."""

from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas import config
from atlas.memory import log
from tests.api.google_accounts import connect_google
from tests.api.rpc import Rpc
from tests.api.spoken_decisions import approve as approve_spoken
from tests.api.test_ws_approvals import decide, updates_until_settled
from tests.crm_week.hubspot import MAYAS_RECORDS
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_hubspot import FakeHubSpot
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.reviewer import allowed, blocked, review, unasked
from tests.tools import crm_cards
from tests.tools.crm_cards import PILOT

type Json = dict[str, Any]

ACCOUNT = "vivek@esoteria.ai"
RULE = "Send my follow-up emails without asking"
TO_SAM: Json = {"to": ["sam@acme.com"], "subject": "Follow-up", "body": "Hi Sam, any news?"}
TO_CONTRACT: Json = {"record": PILOT, "changes": {"stage": "Contract sent"}}
REASON = "This moves the Acme pilot to Contract sent. Nobody asked for that change."


@pytest.fixture(autouse=True)
def gmail(rpc: Rpc, browser: TestClient, fake_google: FakeGoogle) -> str:
    config.save_rep_timezone("America/New_York")
    return connect_google(rpc, browser, fake_google, ACCOUNT, name="Vivek Kashyap")


@pytest.fixture
def hubspot(fake_hubspot: FakeHubSpot) -> str:
    fake_hubspot.crm.add(*MAYAS_RECORDS)
    return crm_cards.seed_pages(fake_hubspot)


def _chat(fake_openai: FakeOpenAI, rpc: Rpc, *calls: ToolCall, text: str) -> list[Json]:
    for call in calls:
        fake_openai.reply(call)
    fake_openai.reply("Done.")
    return rpc.submit(rpc.call("session.create")["session_id"], text)


def _cards(events: list[Json]) -> list[Json]:
    return [e["payload"]["card"] for e in events if e["type"] == "approval.request"]


def _send_now(call_id: str = "call-1") -> ToolCall:
    return ToolCall("email_send", {**TO_SAM, "send_now": True}, call_id=call_id)


def _did(rpc: Rpc) -> list[Json]:
    """What Atlas did with cards behind it, newest first, as What Atlas did lists it."""
    records = rpc.call("trail.list", {"kind": "did"})["records"]
    return [record for record in records if record["id"].startswith("card:")]


def test_a_send_under_a_rule_is_a_result_naming_the_rule(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    rpc.call("auto_review.add_rule", {"text": RULE, "kind": "allow_automatically"})
    review(fake_openai, allowed("The user's rule covers this follow-up.", allow_rule=RULE))

    assert _cards(_chat(fake_openai, rpc, _send_now(), text="Send the follow-up to Sam")) == []

    assert len(fake_google.sent(ACCOUNT)) == 1
    [record] = _did(rpc)
    assert record["text"] == "Emailed sam@acme.com: Follow-up"
    assert record["by"] == {"kind": "rule", "name": RULE}
    assert record["went_without_card"] is True
    assert record["out"] is True


def test_an_action_the_user_asked_for_in_a_chat_is_their_ask_though_auto_review_let_it_go(
    fake_openai: FakeOpenAI, rpc: Rpc, hubspot: str
) -> None:
    assert (
        _cards(_chat(fake_openai, rpc, ToolCall("EditCrmRecord", TO_CONTRACT), text="Move it"))
        == []
    )

    [record] = _did(rpc)
    assert record["by"] == {"kind": "asked", "name": None}
    assert record["went_without_card"] is True


def test_always_allow_names_the_account(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle, gmail: str
) -> None:
    rpc.call(
        "permission_levels.set",
        {"connection_id": gmail, "action": "email_send", "level": "always_allow"},
    )

    assert _cards(_chat(fake_openai, rpc, _send_now(), text="Send the follow-up to Sam")) == []

    [record] = _did(rpc)
    assert record["by"] == {"kind": "always_allow", "name": ACCOUNT}
    assert record["went_without_card"] is True


def test_a_blocked_send_waits_on_its_card_and_is_no_result_until_the_users_click(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    review(fake_openai, unasked())
    retry = ToolCall(
        "email_send",
        {**TO_SAM, "send_now": True, "request_approval": True, "block_reason": "Nobody asked."},
        call_id="call-2",
    )

    [card] = _cards(_chat(fake_openai, rpc, _send_now(), retry, text="Check in with Sam"))

    assert [c["id"] for c in rpc.call("approval.list")["cards"]] == [card["id"]]
    assert _did(rpc) == []
    decide(rpc, card, "approve")
    assert updates_until_settled(rpc)[-1]["status"] == "sent"
    [record] = _did(rpc)
    assert record["by"] == {"kind": "yes", "name": None}
    assert record["went_without_card"] is False


def test_allow_once_on_an_auto_review_card_is_one_receipt_on_the_users_yes(
    fake_openai: FakeOpenAI, rpc: Rpc, hubspot: str, fake_hubspot: FakeHubSpot
) -> None:
    review(fake_openai, blocked(REASON))
    retry = ToolCall(
        "EditCrmRecord",
        {**TO_CONTRACT, "request_approval": True, "block_reason": REASON},
        call_id="call-2",
    )
    [card] = _cards(
        _chat(fake_openai, rpc, ToolCall("EditCrmRecord", TO_CONTRACT), retry, text="Tidy the CRM")
    )
    assert card["kind"] == "auto_review.action"

    approve_spoken(rpc, card)
    assert updates_until_settled(rpc)[-1]["status"] == "sent"

    assert len(fake_hubspot.writes) == 1
    [record] = _did(rpc)
    assert record["text"].startswith("Updated ")
    assert record["by"] == {"kind": "spoken", "name": None}
    assert record["went_without_card"] is False


def test_unseen_results_are_filtered_before_paging_and_leave_after_seen(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    clock.now = datetime.now(UTC)
    _chat(fake_openai, rpc, _send_now(), text="Send the follow-up to Sam")
    [sent] = _did(rpc)
    log.append(
        "memory",
        [("add", f"Business fact {i}", None) for i in range(55)],
        session_id=None,
    )

    assert all(r["id"] != sent["id"] for r in rpc.call("trail.list")["records"])
    page = rpc.call("trail.list", {"unseen_results": True, "limit": 1})
    assert [r["id"] for r in page["records"]] == [sent["id"]]
    assert page["next"] is None

    rpc.call("trail.read", {"ids": [sent["id"]]})
    assert rpc.call("trail.list", {"unseen_results": True})["records"] == []
