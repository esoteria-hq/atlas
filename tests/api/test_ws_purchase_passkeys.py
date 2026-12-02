"""A purchase is approved with Approve plus the user's passkey (Grok's spend approval,
`.scratch/approvals-auto-review/issues/11-purchases-need-a-passkey.md`): the card shows the shop,
the exact amount and the payment method; a computer with no passkey is offered to add one; the
engine pays only for a pressed Approve carrying a signature, by the passkey registered on that
computer, over the one-time challenge it issued for that card. Without one, with a forged one, or
spoken, nothing is paid."""

import base64
import json
from typing import Any

import pytest

from tests.api.rpc import Rpc, RpcError
from tests.api.slack_cards import card_of
from tests.api.test_ws_ramp_purchases import app_options, card_asks, fills, propose, ramp
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.fake_passkey import FakePasskey
from tests.fakes.fake_ramp import FakeRamp

__all__ = ["app_options", "ramp"]

type Json = dict[str, Any]

NEEDS_A_PASSKEY = 4012
INVALID_PARAMS = -32602
NEW_MAC = FakePasskey("device-new-mac")


def begin(rpc: Rpc, card: Json, passkey: FakePasskey = NEW_MAC) -> Json:
    return rpc.call(
        "passkey.begin",
        {"approval_id": card["id"], "expected_revision": 1, "device_id": passkey.device_id},
    )


def register(rpc: Rpc, passkey: FakePasskey = NEW_MAC) -> Json:
    return rpc.call(
        "passkey.register",
        {
            "device_id": passkey.device_id,
            "public_key": passkey.public_key,
            "algorithm": passkey.algorithm,
        },
    )


def approve(rpc: Rpc, card: Json, passkey: Json | None, by: str = "pressed") -> Json:
    return rpc.call(
        "approval.decide",
        {
            "approval_id": card["id"],
            "decision": "approve",
            "expected_revision": 1,
            "by": by,
            **({"lit": "opened"} if by == "spoken" else {}),
            "passkey": passkey,
        },
    )


def signed(begun: Json, passkey: FakePasskey = NEW_MAC) -> Json:
    return {"challenge_id": begun["challenge_id"], "signature": passkey.sign(begun["challenge"])}


def test_a_purchase_card_shows_the_shop_exact_amount_and_payment_method(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    _, events = propose(fake_openai, rpc)

    assert card_of(events)["charge"] == {
        "shop": "SaaStr",
        "amount": "$399.00",
        "method": "Ramp Agent Card (Software)",
        "total": None,
        "cancels": False,
        "refused": None,
    }


def test_approve_without_the_passkey_is_refused_and_pays_nothing(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    ramp: FakeRamp,
    fake_cloud_computer: FakeCloudComputer,
) -> None:
    _, events = propose(fake_openai, rpc)

    with pytest.raises(RpcError) as refused:
        approve(rpc, card_of(events), None)

    assert refused.value.code == NEEDS_A_PASSKEY
    assert (card_asks(ramp), fills(fake_cloud_computer)) == ([], [])
    [waiting] = rpc.call("approval.list")["cards"]
    assert waiting["status"] == "pending"


def test_a_computer_with_no_passkey_adds_one_then_its_signature_pays(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    ramp: FakeRamp,
    fake_cloud_computer: FakeCloudComputer,
) -> None:
    _, events = propose(fake_openai, rpc)
    card = card_of(events)

    offered = begin(rpc, card)
    register(rpc)
    asked = begin(rpc, card)
    approved = approve(rpc, card, signed(asked))

    assert offered == {
        "registered": False,
        "charge": {
            "shop": "SaaStr",
            "amount": "$399.00",
            "method": "Ramp Agent Card (Software)",
            "total": None,
            "cancels": False,
            "refused": None,
        },
        "challenge_id": None,
        "challenge": None,
    }
    said = json.loads(base64.b64decode(asked["challenge"]))
    assert (said["card"], said["amount"], said["shop"]) == (card["id"], "$399.00", "SaaStr")
    assert approved["card"]["status"] == "sending"
    assert len(card_asks(ramp)) == 1


def test_a_signature_from_another_key_is_refused_and_pays_nothing(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    ramp: FakeRamp,
    fake_cloud_computer: FakeCloudComputer,
) -> None:
    _, events = propose(fake_openai, rpc)
    card = card_of(events)
    register(rpc)
    asked = begin(rpc, card)

    with pytest.raises(RpcError) as refused:
        approve(rpc, card, signed(asked, FakePasskey(NEW_MAC.device_id)))

    assert refused.value.code == INVALID_PARAMS
    assert (card_asks(ramp), fills(fake_cloud_computer)) == ([], [])


def test_a_spoken_approve_never_pays_even_with_the_passkey(
    fake_openai: FakeOpenAI, rpc: Rpc, ramp: FakeRamp
) -> None:
    _, events = propose(fake_openai, rpc)
    card = card_of(events)
    register(rpc)

    with pytest.raises(RpcError) as refused:
        approve(rpc, card, signed(begin(rpc, card)), by="spoken")

    assert refused.value.message == "This one needs a click."
    assert card_asks(ramp) == []


def test_a_computer_registers_its_passkey_once(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    register(rpc)

    with pytest.raises(RpcError) as refused:
        register(rpc, FakePasskey(NEW_MAC.device_id))

    assert refused.value.code == INVALID_PARAMS


def test_a_key_that_isnt_a_passkey_is_never_registered(rpc: Rpc) -> None:
    with pytest.raises(RpcError) as refused:
        rpc.call(
            "passkey.register",
            {"device_id": "device-x", "public_key": "bm90IGEga2V5", "algorithm": "es256"},
        )

    assert refused.value.code == INVALID_PARAMS


def test_approve_tried_again_under_its_decision_id_with_a_new_signature_pays_once(
    fake_openai: FakeOpenAI, rpc: Rpc, ramp: FakeRamp
) -> None:
    _, events = propose(fake_openai, rpc)
    card = card_of(events)
    register(rpc)
    first = rpc.call(
        "approval.decide",
        {
            "approval_id": card["id"],
            "decision": "approve",
            "decision_id": "pay-once",
            "passkey": signed(begin(rpc, card)),
        },
    )

    # Its answer was lost; Try again signs again, so the same decision carries another signature.
    again = rpc.call(
        "approval.decide",
        {
            "approval_id": card["id"],
            "decision": "approve",
            "decision_id": "pay-once",
            "passkey": {"challenge_id": "another-try", "signature": "c2lnbmVkIGFnYWlu"},
        },
    )

    assert again["card"]["id"] == first["card"]["id"]
    assert len(card_asks(ramp)) == 1
