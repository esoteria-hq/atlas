"""Purchases paid with the user's Ramp Agent Card: the funds it pays from, the fund's limits a
purchase must fit before its card is proposed, and paying once the user approves the purchase card.

The Agent Card's details are fetched into memory only
(docs/adr/2026-10-12-card-numbers-go-from-the-server-to-the-checkout-never-to-the-model.md).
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
# Ramp's audit trail keeps Atlas's reason for each Agent Card.
_RATIONALE = (
    "Atlas, the rep's sales assistant, is buying {item} from {merchant} ({site}) for {amount} at"
    " the rep's request; the rep approved this purchase in Atlas."
)


def funds(answer: Json) -> list[Json]:
    """The funds an Agent Card pays from, in Ramp's order. Ramp doesn't document its answer field
    by field, so anything not read here is ignored."""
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
    return {"fund_id": fund["id"], "name": label(fund)}


def label(fund: Json) -> str:
    return f"{AGENT_CARD} ({fund['name']})"


def names(fund: Json) -> set[str]:
    return {
        "ramp",
        "agent card",
        AGENT_CARD.lower(),
        label(fund).lower(),
        str(fund["name"]).lower(),
        str(fund["id"]).lower(),
    }


def over_limit(fund: Json, amount: Json) -> str | None:
    """Why Ramp would refuse `amount` on `fund`, in Ramp's terms; None when it fits or the fund
    isn't in the amount's currency."""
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
    """Fetch the Agent Card into memory and pay at the checkout once. Never raises for Ramp's or
    the cloud computer's sake."""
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
