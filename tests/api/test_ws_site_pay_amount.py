"""A website's Pay button is paid with the user's passkey over the amount the button says, else
the page's total: the card shows that amount and the challenge the passkey signs names it, never
"Not known"; the page's total shows beside the button's amount when the page says another. When
neither names one amount, the yes is refused and nothing is signed or clicked."""

import base64
import json
from typing import Any

import pytest

from atlas.integrations.cloud_computer_types import Parked, ParkedField
from tests.api.cloud_computers import name_cloud_computer
from tests.api.rpc import Rpc, RpcError
from tests.api.tool_runs import browse
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.fake_passkey import FakePasskey

type Json = dict[str, Any]

PAGE = "https://billing.northwind.example/renewal"
MAC = FakePasskey("device-mac")
UNREAD = "Atlas couldn't read how much this pays, so you can pay it on the page yourself."


def _pay_card(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
    button: str,
    total: str = "",
) -> Json:
    """Atlas proposes pressing the billing page's `button`; the card waiting for the user."""
    name_cloud_computer()
    fake_cloud_computer.page(PAGE, title="Northwind billing", snapshot=f"[31]<button />{button}")
    fake_cloud_computer.parks(
        31,
        Parked(
            parked_id="parked-renewal",
            url=PAGE,
            title="Northwind billing",
            button=button,
            fields=[ParkedField("Amount", "$1,200")],
            picture="",
            total=total,
        ),
    )
    browse(
        fake_openai,
        rpc,
        "Pay the Northwind renewal on its billing page.",
        ToolCall("OpenUrl", {"url": PAGE}),
        ToolCall("ProposeElementClick", {"ref": 31, "summary": "Pay the Northwind renewal"}),
    )
    [card] = rpc.call("approval.list")["cards"]
    return card


def _signed_words(rpc: Rpc, card: Json) -> Json:
    """The words the user's passkey would sign to approve `card`."""
    rpc.call(
        "passkey.register",
        {"device_id": MAC.device_id, "public_key": MAC.public_key, "algorithm": MAC.algorithm},
    )
    begun = rpc.call(
        "passkey.begin",
        {"approval_id": card["id"], "expected_revision": 1, "device_id": MAC.device_id},
    )
    return json.loads(base64.b64decode(begun["challenge"]))


def test_the_pay_buttons_amount_is_what_the_card_shows_and_the_passkey_signs(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    card = _pay_card(fake_openai, rpc, fake_cloud_computer, "Pay $1,200")

    said = _signed_words(rpc, card)

    assert card["charge"]["amount"] == "$1,200"
    assert (said["shop"], said["amount"]) == ("billing.northwind.example", "$1,200")


def test_a_pay_button_that_names_no_amount_pays_the_pages_total(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    card = _pay_card(
        fake_openai, rpc, fake_cloud_computer, "Pay now", total="Total due today $1,296.00"
    )

    said = _signed_words(rpc, card)

    assert (card["charge"]["amount"], card["charge"]["total"]) == ("$1,296.00", None)
    assert said["amount"] == "$1,296.00"


def test_a_pay_whose_button_and_page_name_no_amount_is_refused_and_nothing_is_clicked(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    card = _pay_card(fake_openai, rpc, fake_cloud_computer, "Pay now")

    with pytest.raises(RpcError) as challenged:
        _signed_words(rpc, card)
    with pytest.raises(RpcError) as approved:
        rpc.call(
            "approval.decide",
            {
                "approval_id": card["id"],
                "expected_revision": 1,
                "decision": "approve",
                "passkey": {"challenge_id": "made-up", "signature": MAC.sign("bWFkZS11cA==")},
            },
        )

    assert challenged.value.message == UNREAD
    assert approved.value.message == UNREAD
    assert [each for each in fake_cloud_computer.requests if each.path == "/parked/send"] == []
    [waiting] = [each for each in rpc.call("approval.list")["cards"] if each["id"] == card["id"]]
    assert waiting["status"] == "pending"


def test_a_pay_of_no_amount_says_why_on_its_card_before_any_press(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    """Live 2026-11-25 such a card offered Pay now, and only its press said it couldn't go."""
    unread = _pay_card(fake_openai, rpc, fake_cloud_computer, "Pay now")

    assert unread["charge"]["refused"] == UNREAD


def test_a_pay_with_an_amount_is_refused_nothing_up_front(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    card = _pay_card(fake_openai, rpc, fake_cloud_computer, "Pay $1,200")

    assert (card["charge"]["cancels"], card["charge"]["refused"]) == (False, None)


def test_a_cancel_reads_as_a_cancel_with_no_amount_and_still_takes_the_passkey(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    """Live 2026-11-25 "Cancel subscription" read as a payment of "Not known", with the plan's
    price as its page total."""
    card = _pay_card(
        fake_openai,
        rpc,
        fake_cloud_computer,
        "Cancel subscription",
        total="Renews Friday at $1,200 a year",
    )

    said = _signed_words(rpc, card)

    assert card["yes_word"] == "Cancel subscription"
    assert (card["charge"]["cancels"], card["charge"]["total"]) == (True, None)
    assert card["charge"]["refused"] is None
    assert said["shop"] == "billing.northwind.example"


def test_a_fee_for_cancelling_is_a_payment_its_card_shows(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    """Hiding a cancellation fee's amount would leave the passkey signing a sum the card never
    showed."""
    card = _pay_card(fake_openai, rpc, fake_cloud_computer, "Pay $50 cancellation fee")

    assert (card["charge"]["cancels"], card["charge"]["amount"]) == (False, "$50")
    assert _signed_words(rpc, card)["amount"] == "$50"


def test_a_subscribe_that_says_cancel_anytime_pays_the_pages_total(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    card = _pay_card(
        fake_openai,
        rpc,
        fake_cloud_computer,
        "Subscribe, cancel anytime",
        total="Total due today $1,296.00",
    )

    assert (card["charge"]["cancels"], card["charge"]["amount"]) == (False, "$1,296.00")
    assert _signed_words(rpc, card)["amount"] == "$1,296.00"


def test_the_pages_total_shows_beside_the_amount_when_it_differs_and_is_not_signed(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    card = _pay_card(
        fake_openai, rpc, fake_cloud_computer, "Pay $1,200", total="Total due today $1,296.00"
    )

    said = _signed_words(rpc, card)

    assert (card["charge"]["amount"], card["charge"]["total"]) == ("$1,200", "$1,296.00")
    assert said["amount"] == "$1,200"
    assert "$1,296.00" not in json.dumps(said)


def test_a_total_the_button_already_says_is_not_shown_again(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    card = _pay_card(
        fake_openai, rpc, fake_cloud_computer, "Pay $1,200", total="Order total $1,200.00"
    )

    assert (card["charge"]["amount"], card["charge"]["total"]) == ("$1,200", None)
