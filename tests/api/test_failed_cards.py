"""A card whose yes failed with nothing gone never vanishes."""

import asyncio
import threading
import uuid
from contextlib import closing
from typing import Any

import pytest

from atlas.approvals import approvals as carrying_out
from atlas.store import approvals, sessions
from atlas.store.db import connect
from tests.api.rpc import Rpc, RpcError
from tests.api.test_ws_approvals import updates_until_settled
from tests.waits import HANG_GUARD, until

type Json = dict[str, Any]

APOLLO: Json = {
    "work": "apollo.emails",
    "app": "Apollo",
    "action": "Get work emails",
    "prospect_list": "Sustainability heads",
    "count": 40,
    "most": 64,
    "unit": "people",
    "credits_each": 1.0,
    "estimated_credits": 40.0,
    "balance": 1250.0,
}


def _apollo_card(rpc: Rpc) -> str:
    with closing(connect()) as database:
        session = uuid.uuid4().hex
        sessions.create_session(database, session, source="chat", model="gpt", now=1.0)
        return approvals.create_card(
            database,
            session_id=session,
            tool_call_id="call-1",
            connection_id="gone-connection",
            account="dana@northwind.io",
            kind="credits.spend",
            payload=APOLLO,
            summary="Get emails from Apollo for “Sustainability heads”",
            now=1.0,
        ).id


def _listed(rpc: Rpc) -> dict[str, Json]:
    return {card["id"]: card for card in rpc.call("approval.list")["cards"]}


def _failed(rpc: Rpc, card_id: str, decision: str) -> Json:
    rpc.call("approval.decide", {"approval_id": card_id, "decision": decision, "by": "pressed"})
    [*_, settled] = updates_until_settled(rpc)
    return settled


def test_a_yes_that_failed_with_nothing_gone_stays_as_a_stuck_card_and_try_again_runs_it_again(
    rpc: Rpc,
) -> None:
    card_id = _apollo_card(rpc)

    failed = _failed(rpc, card_id, "approve")

    assert (failed["status"], failed["lifecycle"]["stuck"]) == ("failed", True)
    assert "no credits were spent" in failed["lifecycle"]["problem"]
    assert _listed(rpc)[card_id]["lifecycle"]["stuck"] is True
    again = _failed(rpc, card_id, "try_again")
    assert (again["status"], again["lifecycle"]["stuck"]) == ("failed", True)


def test_every_try_again_on_a_card_that_failed_again_runs_it_again(rpc: Rpc) -> None:
    card_id = _apollo_card(rpc)
    _failed(rpc, card_id, "approve")

    for _ in range(3):
        pressed = rpc.call(
            "approval.decide",
            {
                "approval_id": card_id,
                "decision": "try_again",
                "by": "pressed",
                "decision_id": uuid.uuid4().hex,
            },
        )["card"]
        assert pressed["status"] == "sending"
        [*_, settled] = updates_until_settled(rpc)
        assert (settled["status"], settled["lifecycle"]["stuck"]) == ("failed", True)


def test_a_try_again_while_the_card_is_still_going_is_refused_with_its_reason(
    rpc: Rpc, monkeypatch: pytest.MonkeyPatch
) -> None:
    card_id = _apollo_card(rpc)
    _failed(rpc, card_id, "approve")
    going, let_go = threading.Event(), threading.Event()
    carry_out = carrying_out.execute

    async def held(card: approvals.Card, *args: Any) -> approvals.Card:
        going.set()
        await asyncio.to_thread(let_go.wait, HANG_GUARD)
        return await carry_out(card, *args)

    monkeypatch.setattr("atlas.approvals.approvals.execute", held)
    try_again = {"approval_id": card_id, "decision": "try_again", "by": "pressed"}
    pressed = rpc.call("approval.decide", {**try_again, "decision_id": uuid.uuid4().hex})["card"]
    assert pressed["status"] == "sending"
    until(going.is_set)

    try:
        with pytest.raises(RpcError) as refused:
            rpc.call("approval.decide", {**try_again, "decision_id": uuid.uuid4().hex})
    finally:
        let_go.set()

    assert "Only a card that didn't go can be tried again." in str(refused.value)
    [*_, settled] = updates_until_settled(rpc)
    assert (settled["status"], settled["lifecycle"]["stuck"]) == ("failed", True)


def test_dismissing_a_failed_card_takes_it_off_and_what_atlas_did_still_says_it_didnt_go(
    rpc: Rpc,
) -> None:
    card_id = _apollo_card(rpc)
    _failed(rpc, card_id, "approve")

    dismissed = rpc.call(
        "approval.decide", {"approval_id": card_id, "decision": "dismiss", "by": "pressed"}
    )["card"]

    assert (dismissed["status"], dismissed["lifecycle"]["stuck"]) == ("failed", False)
    assert card_id not in _listed(rpc)
    records = {r["id"]: r for r in rpc.call("trail.list", {})["records"]}
    assert records[f"card:{card_id}"]["detail"].startswith("Didn't go:")
    with pytest.raises(RpcError):
        rpc.call(
            "approval.decide", {"approval_id": card_id, "decision": "try_again", "by": "pressed"}
        )


def test_try_again_is_only_for_a_card_that_failed(rpc: Rpc) -> None:
    card_id = _apollo_card(rpc)
    with pytest.raises(RpcError):
        rpc.call(
            "approval.decide", {"approval_id": card_id, "decision": "try_again", "by": "pressed"}
        )
    assert not _listed(rpc)[card_id]["lifecycle"].get("stuck")


def test_spoken_retry_cannot_authorize_a_click_only_card(rpc: Rpc) -> None:
    card_id = _apollo_card(rpc)
    _failed(rpc, card_id, "approve")

    with pytest.raises(RpcError) as refused:
        rpc.call(
            "approval.decide",
            {"approval_id": card_id, "decision": "try_again", "by": "spoken"},
        )

    assert refused.value.code == 4011
    waiting = _listed(rpc)[card_id]
    assert (waiting["status"], waiting["lifecycle"]["stuck"]) == ("failed", True)


def test_not_now_sets_a_stuck_card_aside_until_the_morning_still_stuck(rpc: Rpc) -> None:
    card_id = _apollo_card(rpc)
    _failed(rpc, card_id, "approve")

    aside = rpc.call(
        "approval.decide", {"approval_id": card_id, "decision": "not_now", "by": "pressed"}
    )["card"]

    assert (aside["status"], aside["lifecycle"]["stuck"]) == ("failed", True)
    assert aside["lifecycle"]["set_aside_until"] is not None
    assert card_id not in {card["id"] for card in rpc.call("approval.list")["cards"]}
    back = rpc.call(
        "approval.decide", {"approval_id": card_id, "decision": "back_now", "by": "pressed"}
    )["card"]
    assert back["lifecycle"]["set_aside_until"] is None
    assert _listed(rpc)[card_id]["lifecycle"]["stuck"] is True
    again = rpc.call(
        "approval.decide", {"approval_id": card_id, "decision": "not_now", "by": "pressed"}
    )["card"]
    assert again["lifecycle"]["set_aside_until"] is not None
    assert card_id not in _listed(rpc)
    back_again = rpc.call(
        "approval.decide", {"approval_id": card_id, "decision": "back_now", "by": "pressed"}
    )["card"]
    assert back_again["lifecycle"]["set_aside_until"] is None
    assert _listed(rpc)[card_id]["lifecycle"]["stuck"] is True


def test_bringing_back_a_dismissed_failed_card_restores_it_as_stuck(rpc: Rpc) -> None:
    card_id = _apollo_card(rpc)
    _failed(rpc, card_id, "approve")
    rpc.call("approval.decide", {"approval_id": card_id, "decision": "dismiss", "by": "pressed"})
    assert card_id not in _listed(rpc)

    restored = rpc.call("trail.bring_back", {"card": "approval", "id": card_id})

    assert restored == {"accepted": True, "brought": "card"}
    assert _listed(rpc)[card_id]["lifecycle"]["stuck"] is True
