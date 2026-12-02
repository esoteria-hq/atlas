"""Auto Review's numbers over /ws (`auto_review.numbers`), as Settings → Auto-review shows them:
of the last 30 days, how many actions it checked, how many it let go and how many it stopped (a
block or a failed review), and of those stopped how many the user then allowed (Allow once,
Always allow, Send on the card a block held), turned down, or still has waiting. A review older
than 30 days isn't counted."""

from contextlib import closing
from typing import Any

import pytest

from atlas.store.db import connect
from tests.api.rpc import Rpc
from tests.api.test_ws_approvals import updates_until_settled
from tests.crm_week.hubspot import MAYAS_RECORDS
from tests.fakes.fake_hubspot import FakeHubSpot
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.reviewer import allowed, blocked, review
from tests.tools import crm_cards
from tests.tools.crm_cards import PILOT

type Json = dict[str, Any]

REASON = "This moves the Acme pilot. Nobody asked for that change."
# 2026-09-01, far longer ago than 30 days.
LONG_AGO = 1_788_220_800.0


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"rolodex_check_every": 3600.0, "look_every": 0.01}


@pytest.fixture(autouse=True)
def hubspot(fake_hubspot: FakeHubSpot) -> str:
    fake_hubspot.crm.add(*MAYAS_RECORDS)
    return crm_cards.seed_pages(fake_hubspot)


def _move(stage: str) -> Json:
    return {"record": PILOT, "changes": {"stage": stage}}


def _allowed_change(fake_openai: FakeOpenAI, rpc: Rpc, stage: str) -> None:
    review(fake_openai, allowed())
    fake_openai.reply(ToolCall("EditCrmRecord", _move(stage), call_id="call-1"))
    fake_openai.reply("Done.")
    rpc.submit(rpc.call("session.create")["session_id"], f"Move the Acme pilot to {stage}")


def _stopped(fake_openai: FakeOpenAI, rpc: Rpc, stage: str, *, retried: bool = True) -> Json | None:
    """A chat whose CRM change Auto Review blocks; with `retried`, Atlas's retry asks the user and
    its Auto Review card comes back."""
    review(fake_openai, blocked(REASON))
    fake_openai.reply(ToolCall("EditCrmRecord", _move(stage), call_id="call-1"))
    if retried:
        retry = {**_move(stage), "request_approval": True, "block_reason": REASON}
        fake_openai.reply(ToolCall("EditCrmRecord", retry, call_id="call-2"))
    fake_openai.reply("Done.")
    events = rpc.submit(rpc.call("session.create")["session_id"], "Tidy the Acme pilot")
    cards = [e["payload"]["card"] for e in events if e["type"] == "approval.request"]
    return cards[0] if cards else None


def _numbers(rpc: Rpc) -> Json:
    return rpc.call("auto_review.numbers")


def test_a_new_user_has_nothing_checked_yet(rpc: Rpc) -> None:
    assert _numbers(rpc) == {
        "days": 30,
        "checked": 0,
        "allowed": 0,
        "stopped": 0,
        "then_allowed": 0,
        "then_denied": 0,
        "waiting": 0,
    }


def test_it_counts_what_it_let_go_what_it_stopped_and_what_the_user_did_with_each(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    _allowed_change(fake_openai, rpc, "Contract sent")
    _allowed_change(fake_openai, rpc, "Qualified to buy")
    allowed_once = _stopped(fake_openai, rpc, "Appointment scheduled")
    denied = _stopped(fake_openai, rpc, "Presentation scheduled")
    waiting = _stopped(fake_openai, rpc, "Decision maker bought-in")
    _stopped(fake_openai, rpc, "Contract sent", retried=False)
    assert allowed_once and denied and waiting

    rpc.call("approval.decide", {"approval_id": allowed_once["id"], "decision": "approve"})
    assert updates_until_settled(rpc)[-1]["status"] == "sent"
    rpc.call("approval.decide", {"approval_id": denied["id"], "decision": "dismiss"})

    assert _numbers(rpc) == {
        "days": 30,
        "checked": 6,
        "allowed": 2,
        "stopped": 4,
        "then_allowed": 1,
        "then_denied": 1,
        "waiting": 1,
    }


def test_a_review_older_than_thirty_days_isnt_counted(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    _allowed_change(fake_openai, rpc, "Contract sent")
    _stopped(fake_openai, rpc, "Qualified to buy")
    assert _numbers(rpc)["checked"] == 2
    # Both reviews long ago: the Trace's record of each, and the block's.
    with closing(connect()) as database:
        database.execute(
            "UPDATE trace_tool_calls SET started_at = ?, ended_at = ? WHERE name = 'auto_review'",
            (LONG_AGO, LONG_AGO),
        )
        database.execute("UPDATE auto_review_blocks SET created_at = ?", (LONG_AGO,))
        database.commit()

    assert _numbers(rpc)["checked"] == 0
