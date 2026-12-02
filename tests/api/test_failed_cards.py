"""A card whose yes failed with nothing gone never vanishes: it stays in front of the rep as a stuck
card (`stuck` on the card, in `approval.list`) with the problem in words, Try again (`try_again`,
the same approved action run once more) and Dismiss; a card whose outcome is unknown keeps its
"did it go through?" question instead (`.scratch/card-system/spec.md` decision 1)."""

import uuid
from contextlib import closing
from typing import Any

import pytest

from atlas.store import approvals, sessions
from atlas.store.db import connect
from tests.api.rpc import Rpc, RpcError
from tests.api.test_ws_approvals import updates_until_settled

type Json = dict[str, Any]

# Credits to spend through an Apollo the rep no longer has connected: approving it fails, and
# nothing is spent.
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
    """A credits card with no work behind it, as the sample world seeds one."""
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

    assert (failed["status"], failed["stuck"]) == ("failed", True)
    assert "no credits were spent" in failed["problem"]
    assert _listed(rpc)[card_id]["stuck"] is True
    again = _failed(rpc, card_id, "try_again")
    assert (again["status"], again["stuck"]) == ("failed", True)


def test_dismissing_a_failed_card_takes_it_off_and_what_atlas_did_still_says_it_didnt_go(
    rpc: Rpc,
) -> None:
    card_id = _apollo_card(rpc)
    _failed(rpc, card_id, "approve")

    dismissed = rpc.call(
        "approval.decide", {"approval_id": card_id, "decision": "dismiss", "by": "pressed"}
    )["card"]

    assert (dismissed["status"], dismissed["stuck"]) == ("failed", False)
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
    assert _listed(rpc)[card_id]["stuck"] is False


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
    assert (waiting["status"], waiting["stuck"]) == ("failed", True)


def test_not_now_sets_a_stuck_card_aside_until_the_morning_still_stuck(rpc: Rpc) -> None:
    # Home and Needs you give every card Not now, a stuck one too.
    card_id = _apollo_card(rpc)
    _failed(rpc, card_id, "approve")

    aside = rpc.call(
        "approval.decide", {"approval_id": card_id, "decision": "not_now", "by": "pressed"}
    )["card"]

    assert (aside["status"], aside["stuck"]) == ("failed", True)
    assert aside["set_aside_until"] is not None
    assert card_id not in {card["id"] for card in rpc.call("approval.list")["cards"]}
    back = rpc.call(
        "approval.decide", {"approval_id": card_id, "decision": "back_now", "by": "pressed"}
    )["card"]
    assert back["set_aside_until"] is None
    assert _listed(rpc)[card_id]["stuck"] is True
