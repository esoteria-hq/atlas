"""Purchases paid with the rep's Ramp Agent Card: the funds it pays from, as Pay with lists them,
the fund's limits a purchase must fit before its card is proposed, and paying once the rep
approves the purchase card (`finance.buy`, `provider` "ramp").

Ramp doesn't ask the rep to approve an Agent Card (`.scratch/finance-connections/catalogue.md`,
answers 1), so Atlas's Approve is the yes. On Approve, Ramp's integration fetches the Agent Card's
details for this purchase (`ramp.agent_card`, never through a finance tool) into memory only, and
the cloud computer fills the checkout and pays, once (`checkouts.pay`). A card left paying by a
restart ends unknown at the next start, never paid twice
(docs/adr/2026-10-12-card-numbers-go-from-the-server-to-the-checkout-never-to-the-model.md).

Ramp's answer listing the funds isn't documented field by field: each fund's `id`,
`display_name`, `currency`, and `available_balance` and `max_transaction_amount` in whole units
(or Atlas's money) are read; anything else is ignored.
"""

import logging
import sqlite3
from typing import Any, cast

import httpx

from atlas.approvals.checkouts import NO_CLOUD_COMPUTER, Paid, pay
from atlas.approvals.purchases import NOTHING_CHARGED
from atlas.config import finance_switched_on
from atlas.connections.reach import Reach
from atlas.integrations import money, ramp
from atlas.integrations.errors import ProviderError
from atlas.store.approvals import Card, JsonObject

logger = logging.getLogger(__name__)

type Json = dict[str, Any]

AGENT_CARD = "Ramp Agent Card"
# Atlas's reason for each Agent Card, which Ramp's audit trail keeps.
_RATIONALE = (
    "Atlas, the rep's sales assistant, is buying {item} from {merchant} ({site}) for {amount} at"
    " the rep's request; the rep approved this purchase in Atlas."
)


def funds(answer: Json) -> list[Json]:
    """The funds an Agent Card pays from, in Ramp's order: each its `id`, `name`, `currency`,
    and `per_purchase` and `balance` as money (None where Ramp sets none)."""
    listed = answer.get("funds")
    found: list[Json] = []
    for each in cast(list[object], listed) if isinstance(listed, list) else []:
        if not isinstance(each, dict) or not cast(Json, each).get("id"):
            continue
        given = cast(Json, each)
        currency = str(given.get("currency") or "USD").upper()
        found.append(
            {
                "id": str(given["id"]),
                "name": str(given.get("display_name") or given["id"]),
                "currency": currency,
                "per_purchase": _money(given.get("max_transaction_amount"), currency),
                "balance": _money(given.get("available_balance"), currency),
            }
        )
    return found


def card_shown(fund: Json) -> Json:
    """The Agent Card as a purchase card keeps it: the fund it pays from, and its words."""
    return {"fund_id": fund["id"], "name": label(fund)}


def label(fund: Json) -> str:
    """The Agent Card under Pay with: "Ramp Agent Card (Software)"."""
    return f"{AGENT_CARD} ({fund['name']})"


def names(fund: Json) -> set[str]:
    """What `pay_with` may call the Agent Card paying from `fund`."""
    return {
        "ramp",
        "agent card",
        AGENT_CARD.lower(),
        label(fund).lower(),
        str(fund["name"]).lower(),
        str(fund["id"]).lower(),
    }


def over_limit(fund: Json, amount: Json) -> str | None:
    """Why Ramp would refuse `amount` (money) on `fund`, in Ramp's terms; None when it fits or the
    fund isn't in the amount's currency."""
    if amount["currency"] != fund["currency"]:
        return None
    for field, words in (
        ("per_purchase", "the {name} fund's Ramp limit of {limit} a purchase"),
        ("balance", "what's left on the {name} fund in Ramp ({limit})"),
    ):
        cap = cast(Json | None, fund.get(field))
        if cap is not None and int(cap["amount_minor"]) < int(amount["amount_minor"]):
            shown = words.format(name=fund["name"], limit=cap["display"])
            return (
                f"{amount['display']} is over {shown}, so Atlas didn't propose it. Ask your Ramp"
                " admin to raise it, or pay with another card."
            )
    return None


async def execute(card: Card, reach: Reach, database: sqlite3.Connection) -> Paid:
    """The rep approved a Ramp purchase: fetch the Agent Card into memory and pay at the
    checkout once. Never raises for Ramp's or the cloud computer's sake."""
    if not finance_switched_on("ramp"):
        return Paid("failed", problem="Ramp was switched off, so nothing was bought.")
    computer = reach.using.cloud_computer
    if computer is None:
        return Paid("failed", problem=NO_CLOUD_COMPUTER)
    try:
        http = reach.http
        asked = card_ask(card.payload)
        one_time = await reach.call(lambda token: ramp.agent_card(http, token, asked))
    except ProviderError as error:
        return Paid("failed", problem=f"{error} {NOTHING_CHARGED}")
    except httpx.HTTPError as error:
        logger.warning("Ramp didn't answer for an Agent Card: %s", type(error).__name__)
        return Paid("failed", problem=f"Ramp didn't hand over the card. {NOTHING_CHARGED}")
    try:
        return await pay(card, computer, one_time, valid_until="", database=database)
    finally:
        del one_time


def card_ask(payload: JsonObject) -> Json:
    """What Ramp's Agent Card tool is asked for the purchase card's payload."""
    amount = cast(Json, payload["amount"])
    rationale = _RATIONALE.format(
        item=payload["item"],
        merchant=payload["merchant"],
        site=payload["merchant_url"],
        amount=amount["display"],
    )
    return {
        "fund_id": cast(Json, payload["card"])["fund_id"],
        "amount": money.as_major(int(amount["amount_minor"]), str(amount["currency"])),
        "currency_code": str(amount["currency"]),
        "merchant_name": payload["merchant"],
        "merchant_url": payload["merchant_url"],
        "merchant_country_code": str(payload.get("merchant_country") or "US"),
        "rationale": rationale[:1024],
    }


def _money(value: object, currency: str) -> Json | None:
    if isinstance(value, dict) and "amount_minor" in value:
        return cast(Json, value)
    if isinstance(value, int | float | str) and not isinstance(value, bool) and str(value):
        try:
            return money.from_major(str(value), currency)
        except ArithmeticError:
            return None
    return None
