"""A user says yes on an opened card and confirms when the engine asks."""

import time

from tests.api.rpc import Json, Rpc, RpcError
from tests.waits import HANG_GUARD


def voice(card: Json, **extra: object) -> Json:
    return {
        "approval_id": card["id"],
        "decision": "approve",
        "by": "spoken",
        "lit": "opened",
        "expected_revision": card["content_revision"],
        **extra,
    }


def challenge(rpc: Rpc, decision: Json) -> Json:
    try:
        rpc.call("approval.decide", decision)
    except RpcError as refused:
        assert refused.code == 4015
        assert refused.data is not None
        return refused.data
    raise AssertionError("The first spoken yes sent without its required confirmation.")


def settled(rpc: Rpc, identifier: str) -> Json:
    until = time.monotonic() + HANG_GUARD
    while True:
        card = next(
            c
            for c in rpc.call("approval.list", {"include_recent": True})["cards"]
            if c["id"] == identifier
        )
        if card["status"] not in {"pending", "sending"}:
            return card
        assert time.monotonic() < until
        time.sleep(0.02)


def approve(rpc: Rpc, card: Json) -> Json:
    decision = {
        "approval_id": card["id"],
        "decision": "approve",
        "by": "spoken",
        "lit": "opened",
        "expected_revision": card.get("content_revision", 1),
    }
    try:
        return rpc.call("approval.decide", decision)
    except RpcError as refused:
        if refused.code != 4015 or not refused.data or not refused.data.get("confirm_id"):
            raise
        return rpc.call("approval.decide", {**decision, "confirm_id": refused.data["confirm_id"]})
