"""Purchase cards (`finance.buy` on the wire): something bought on a checkout Atlas filled on its
cloud computer, paid with the user's Ramp Agent Card or a card in their Link wallet (`provider`).

Ramp asks nobody, so a Ramp purchase waits for the user's Buy in Atlas
(docs/adr/2026-10-12-every-finance-change-waits-for-a-finance-card.md).
"""

import re
from typing import Any, cast

from atlas.integrations import money
from atlas.integrations.link import LIMIT_CURRENCY
from atlas.store.approvals import Card, JsonObject

type Json = dict[str, Any]

LINK, RAMP = "link", "ramp"
WAITING_IN_LINK = "Waiting for you in Link"
NOTHING_CHARGED = "Nothing was charged."
UNKNOWN_PURCHASE = (
    "Atlas can't tell whether the purchase went through: check your Link activity and the site"
    " before trying again."
)
UNKNOWN_RAMP_PURCHASE = (
    "Atlas can't tell whether the purchase went through: check your Ramp transactions and the"
    " site before trying again."
)
_LIMITS = (
    ("per_transaction", "limit", "your Link limit of {limit} a purchase"),
    ("daily", "remaining", "what's left of your Link limit today ({limit} left)"),
    ("thirty_day", "remaining", "what's left of your Link limit for 30 days ({limit} left)"),
)
# Link wants at least this many characters saying what the purchase is for.
_CONTEXT_CHARS = 100


def link_cards(methods: Json) -> list[Json]:
    """The cards in the user's Link wallet (`payment_methods_list`), their default card first."""
    cards = [
        cast(Json, method)
        for method in cast(list[object], methods.get("payment_details") or [])
        if isinstance(method, dict) and isinstance(cast(Json, method).get("card_details"), dict)
    ]
    return sorted(cards, key=lambda card: not card.get("is_default"))


def card_shown(card: Json) -> Json:
    details = cast(Json, card["card_details"])
    return {
        "id": str(card["id"]),
        "brand": str(details.get("brand") or "Card").title(),
        "last4": str(details.get("last4") or ""),
    }


def over_limit(me: Json, amount: Json) -> str | None:
    """Why Link would refuse `amount` under the user's limits, in Link's terms; None when it fits
    or Link's limits aren't in its currency."""
    if amount["currency"] != LIMIT_CURRENCY:
        return None
    limits = me.get("agent_wallet_spend_limits")
    if not isinstance(limits, dict):
        return None
    for name, field, words in _LIMITS:
        limit = cast(Json, limits).get(name)
        cap = cast(Json, limit).get(field) if isinstance(limit, dict) else None
        if isinstance(cap, dict) and int(cast(Json, cap)["amount_minor"]) < amount["amount_minor"]:
            shown = words.format(limit=cast(Json, cap)["display"])
            return (
                f"{amount['display']} is over {shown}, so Atlas didn't ask you in Link. Raise the"
                " limit in Link, or buy it yourself."
            )
    return None


def spend_ask(payload: JsonObject, *, test: bool) -> Json:
    """Link's spend request for the purchase card's payload: the amount in minor units, and a
    context of at least 100 characters."""
    amount = cast(Json, payload["amount"])
    currency = str(amount["currency"]).lower()
    return {
        "amount": amount["amount_minor"],
        "currency": currency,
        "merchant_name": payload["merchant"],
        "merchant_url": payload["merchant_url"],
        "context": context_words(payload),
        "payment_details": cast(Json, payload["card"])["id"],
        "line_items": [
            {
                "name": line["name"],
                "quantity": line["quantity"],
                "unit_amount": cast(Json, line["unit_amount"])["amount_minor"],
            }
            for line in cast(list[Json], payload["line_items"])
        ],
        "credential_type": "card",
        "test": test,
    }


def context_words(payload: JsonObject) -> str:
    amount = cast(Json, payload["amount"])
    lines = "; ".join(
        f"{line['quantity']} x {line['name']}" for line in cast(list[Json], payload["line_items"])
    )
    words = (
        f"Atlas, your sales assistant, is buying {payload['item']} from {payload['merchant']}"
        f" ({payload['merchant_url']}) for {amount['display']}, as you asked: {lines}. It filled"
        " the checkout on its own cloud computer and pays there once you allow it."
    )
    return words if len(words) >= _CONTEXT_CHARS else words.ljust(_CONTEXT_CHARS)


def summary(payload: JsonObject) -> str:
    amount = cast(Json, payload["amount"])
    paying = f"your {card_words(payload)}" if provider(payload) == RAMP else card_words(payload)
    return f"Buy {payload['item']} from {payload['merchant']} for {amount['display']} with {paying}"


def provider(payload: JsonObject) -> str:
    return str(payload.get("provider") or LINK)


def card_words(payload: JsonObject) -> str:
    card = cast(Json, payload["card"])
    if provider(payload) == RAMP:
        return str(card["name"])
    return f"{card['brand']} ending {card['last4']}"


def paid_with(payload: JsonObject, last4: str) -> str:
    if provider(payload) == RAMP:
        return f"your Ramp Agent Card ending {last4}"
    return f"Link's one-time card ending {last4}"


def receipt(card: Card) -> Json | None:
    """A paid purchase's receipt, each part None when nobody said it; None for a purchase that
    wasn't paid."""
    if card.status != "sent" or not card.outcome:
        return None
    payload, outcome = card.payload, card.outcome
    last4 = outcome.get("last4")
    if provider(payload) == RAMP:
        paid = f"Ramp ·· {last4}" if last4 else card_words(payload)
    else:
        paid = f"Link ·· {last4}" if last4 else "Link"
    page = cast(Json, outcome.get("page") or {}).get("url")
    return {
        "paid_with": paid,
        "order": order_named(str(outcome.get("confirmation") or "")),
        "page": page if isinstance(page, str) and page.startswith("https://") else None,
    }


def order_named(words: str) -> str | None:
    """The order number a confirmation page's words name after a label; None when none has a digit
    in it, so "Order confirmed" names none."""
    found = _ORDER.search(words)
    return found.group(1) if found else None


_ORDER = re.compile(
    r"\border\s*(?:number|no\.?|id|reference|ref\.?)?\s*[:#]?\s*#?\s*"
    r"((?=[A-Z0-9-]*\d)[A-Z0-9][A-Z0-9-]{2,39})\b",
    re.IGNORECASE,
)


def unknown(payload: JsonObject) -> str:
    return UNKNOWN_RAMP_PURCHASE if provider(payload) == RAMP else UNKNOWN_PURCHASE


def take_over(payload: JsonObject, last4: str, valid_until: str) -> str:
    if provider(payload) == RAMP:
        return (
            "Nothing was paid yet: take over on the Screen and finish the checkout, or ask Atlas to"
            " buy it again."
        )
    until = f" until {valid_until}" if valid_until else ""
    return (
        "Nothing was paid yet: take over on the Screen and finish the checkout. Link's one-time"
        f" card ending {last4} works{until}; find it in Link."
    )


def line_items(given: object, item: str, amount: Json) -> list[Json]:
    """The lines bought; one line of the whole amount when the model gave none. Raises ValueError
    saying what is wrong."""
    if not given:
        return [{"name": item, "quantity": 1, "unit_amount": amount}]
    if not isinstance(given, list):
        raise ValueError("line_items is a list of {name, quantity, unit_amount}.")
    lines: list[Json] = []
    for line in cast(list[object], given):
        if not isinstance(line, dict) or not str(cast(Json, line).get("name") or "").strip():
            raise ValueError("Each of line_items needs a name.")
        each = cast(Json, line)
        quantity = each.get("quantity", 1)
        if not isinstance(quantity, int) or isinstance(quantity, bool) or quantity < 1:
            raise ValueError("A line's quantity is a whole number, at least 1.")
        unit = each.get("unit_amount")
        try:
            unit_amount = (
                money.from_major(str(unit), amount["currency"])
                if unit is not None
                else money.money(amount["amount_minor"] // quantity, amount["currency"])
            )
        except ArithmeticError:
            raise ValueError("A line's unit_amount is a number, such as 49.99.") from None
        lines.append(
            {"name": str(each["name"]).strip(), "quantity": quantity, "unit_amount": unit_amount}
        )
    return lines


def status_line(card: Card) -> str | None:
    """Where the purchase stands; with Ramp, None while it waits for the user's Buy, which the
    card's own key already says."""
    if provider(card.payload) == RAMP:
        return None if card.status == "pending" else _RAMP_STATUS.get(card.status, "Not paid")
    link_status = str(card.payload.get("link_status") or "")
    match card.status:
        case "pending" if link_status == "requires_action":
            return f"{WAITING_IN_LINK}: open Link to finish"
        case "pending":
            return WAITING_IN_LINK
        case "sending":
            return "Allowed in Link: paying on the site"
        case "sent":
            return "Paid"
        case "dismissed":
            return "Cancelled"
        case "unknown":
            return "Couldn't confirm"
        case _:
            return _ENDED.get(link_status, "Not paid")


_RAMP_STATUS = {
    "sending": "Approved: paying on the site",
    "sent": "Paid",
    "dismissed": "Dismissed",
    "unknown": "Couldn't confirm",
}
_ENDED = {
    "denied": "Denied in Link",
    "expired": "Expired: not allowed within 30 minutes",
    "canceled": "Cancelled in Link",
    "failed": "Link couldn't make the card",
}


def card_names(card: Json) -> set[str]:
    details = cast(Json, card["card_details"])
    brand, last4 = str(details.get("brand") or "").lower(), str(details.get("last4") or "")
    nickname = str(card.get("nickname") or card.get("name") or "").lower()
    return {str(card.get("id") or "").lower(), last4, f"{brand} {last4}", nickname} - {""}
