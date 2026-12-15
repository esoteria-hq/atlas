"""Purchase cards (`finance.buy` on the wire): something bought on a checkout Atlas filled on its
cloud computer, paid with the user's Ramp Agent Card or a card in their Link wallet (`provider`).

Ramp asks nobody, so a Ramp purchase waits for the user's Buy in Atlas
(docs/adr/2026-10-12-every-finance-change-waits-for-a-finance-card.md).
"""

import re
import sqlite3
from dataclasses import dataclass
from typing import Any, cast

from atlas.approvals import card_worth
from atlas.approvals.card_refusals import CardRefused
from atlas.integrations import money
from atlas.integrations.link import LIMIT_CURRENCY
from atlas.store import approvals as card_store
from atlas.store.approvals import Card, JsonObject
from atlas.store.db import transaction
from atlas.store.vault import VaultEntry
from atlas.vault_entries import PaymentCardDetails

type Json = dict[str, Any]

LINK, RAMP = "link", "ramp"
VAULT_CARD, SHOP_PAY = "vault_card", "shop_pay"
VAULT_PROVIDERS = frozenset({VAULT_CARD, SHOP_PAY})
CHECKOUT_TTL_SECONDS = 86_400.0
WAITING_IN_LINK = "Waiting for you in Link"
NOTHING_CHARGED = "Nothing was charged."
EXPIRED_PURCHASE = (
    "This checkout approval expired after 24 hours; ask Atlas to prepare a fresh checkout."
)
UNKNOWN_PURCHASE = (
    "Atlas can't tell whether the purchase went through: check your Link activity and the site"
    " before trying again."
)
UNKNOWN_RAMP_PURCHASE = (
    "Atlas can't tell whether the purchase went through: check your Ramp transactions and the"
    " site before trying again."
)
UNKNOWN_VAULT_PURCHASE = (
    "Atlas can't tell whether the purchase went through: check your card activity and the site"
    " before trying again."
)


class PurchaseExpired(CardRefused):
    """Raised when a checkout approval is past its 24-hour expiration window."""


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
    paying = (
        f"your {card_words(payload)}"
        if provider(payload) == RAMP or is_vault(payload)
        else card_words(payload)
    )
    return f"Buy {payload['item']} from {payload['merchant']} for {amount['display']} with {paying}"


def provider(payload: JsonObject) -> str:
    return str(payload.get("provider") or LINK)


def is_vault(payload: JsonObject) -> bool:
    """True when the purchase uses a Vault-stored payment card (`vault_card` or `shop_pay`)."""
    return provider(payload) in VAULT_PROVIDERS


def expires_at(card: Card) -> float | None:
    """Expiration timestamp (Unix seconds) for a finance.buy approval, if one was recorded."""
    raw = card.payload.get("expires_at")
    if isinstance(raw, int | float) and not isinstance(raw, bool) and float(raw) > 0:
        return float(raw)
    return None


def _is_expired(card: Card, now: float) -> bool:
    """True when a checkout approval carries an expires_at deadline that has passed."""
    deadline = expires_at(card)
    return deadline is not None and now >= deadline


def check_not_expired(card: Card, now: float) -> None:
    """Refuse approval or execution of a checkout card whose 24-hour TTL has elapsed."""
    if card.kind == "finance.buy" and _is_expired(card, now):
        raise PurchaseExpired(EXPIRED_PURCHASE)


def vault_provider(details: PaymentCardDetails) -> str:
    """Wire/approval provider identifier for a saved Vault payment card."""
    return SHOP_PAY if details.wallet_kind == "shop_pay" else VAULT_CARD


def vault_card_shown(entry: VaultEntry) -> Json:
    """Non-secret card metadata stored inside a purchase card payload (never number or CVC)."""
    details = cast(PaymentCardDetails, entry.details)
    return {
        "id": entry.id,
        "brand": str(details.brand),
        "last4": details.last4,
        "expiry_month": details.expiry_month,
        "expiry_year": details.expiry_year,
        "wallet_kind": details.wallet_kind,
        "nickname": details.nickname,
        "label": details.display_label(),
        "hint": details.hint,
    }


def vault_card_names(entry: VaultEntry) -> set[str]:
    """Normalized names the model may pass in `pay_with` to select a saved Vault card."""
    details = cast(PaymentCardDetails, entry.details)
    brand = str(details.brand).lower()
    names = {
        entry.id.lower(),
        details.last4.lower(),
        brand,
        f"{brand} {details.last4}".lower(),
        f"{brand} ending {details.last4}".lower(),
        details.nickname.lower(),
        details.display_label().lower(),
    }
    if details.wallet_kind == "shop_pay":
        names.add("shop pay")
    else:
        names.update({"vault", "vault card"})
    return names - {""}


@dataclass(frozen=True)
class VaultProposal:
    """Inputs for creating a Vault-backed `finance.buy` approval card."""

    session_id: str
    tool_call_id: str
    account: str
    payload: JsonObject
    now: float
    card_id: str


@dataclass(frozen=True)
class WalletSwitch:
    """Persisted payload and routing values for a pending purchase wallet change."""

    payload: JsonObject
    connection_id: str | None
    account: str
    expected_revision: int


def propose_vault_card(database: sqlite3.Connection, proposal: VaultProposal) -> Card:
    """Create a pending `finance.buy` card backed by a sealed Vault card (`connection_id=None`)."""
    card = card_store.create_card(
        database,
        session_id=proposal.session_id,
        tool_call_id=proposal.tool_call_id,
        connection_id=None,
        account=proposal.account,
        kind="finance.buy",
        payload=proposal.payload,
        summary=summary(proposal.payload),
        now=proposal.now,
        card_id=proposal.card_id,
    )
    card_worth.value(database, card)
    return card


def switch_wallet(database: sqlite3.Connection, card_id: str, change: WalletSwitch) -> Card | None:
    """Persist a wallet switch on a pending `finance.buy` card; trigger bumps revisions."""
    import json

    shown = json.dumps(change.payload)
    summary_text = summary(change.payload)
    with transaction(database):
        changed = database.execute(
            "UPDATE approvals SET payload = ?, summary = ?, connection_id = ?, account = ?"
            " WHERE id = ? AND status = 'pending' AND content_revision = ?",
            (
                shown,
                summary_text,
                change.connection_id,
                change.account,
                card_id,
                change.expected_revision,
            ),
        ).rowcount
    return card_store.find_card(database, card_id) if changed else None


def card_words(payload: JsonObject) -> str:
    card = cast(Json, payload["card"])
    if provider(payload) == RAMP:
        return str(card["name"])
    if provider(payload) == SHOP_PAY:
        return f"Shop Pay ({card['brand']} ending {card['last4']})"
    return f"{card['brand']} ending {card['last4']}"


def paid_with(payload: JsonObject, last4: str) -> str:
    current = provider(payload)
    if current == RAMP:
        return f"your Ramp Agent Card ending {last4}"
    if current == SHOP_PAY:
        return f"Shop Pay (card ending {last4})"
    if current == VAULT_CARD:
        return f"your Vault card ending {last4}"
    return f"Link's one-time card ending {last4}"


def receipt(card: Card) -> Json | None:
    """A paid purchase's receipt, each part None when nobody said it; None for a purchase that
    wasn't paid."""
    if card.status != "sent" or not card.outcome:
        return None
    payload, outcome = card.payload, card.outcome
    last4 = outcome.get("last4")
    current = provider(payload)
    if current == RAMP:
        paid = f"Ramp ·· {last4}" if last4 else card_words(payload)
    elif current == SHOP_PAY:
        paid = f"Shop Pay ·· {last4}" if last4 else "Shop Pay"
    elif current == VAULT_CARD:
        brand = str(cast(Json, payload.get("card") or {}).get("brand") or "Vault card")
        paid = f"{brand} ·· {last4}" if last4 else brand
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
    current = provider(payload)
    if current == RAMP:
        return UNKNOWN_RAMP_PURCHASE
    if current in VAULT_PROVIDERS:
        return UNKNOWN_VAULT_PURCHASE
    return UNKNOWN_PURCHASE


def take_over(payload: JsonObject, last4: str, valid_until: str) -> str:
    if provider(payload) == RAMP or is_vault(payload):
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
    """Where the purchase stands; with Ramp or Vault cards, None while pending because the card's
    own action button already says Buy."""
    if provider(card.payload) == RAMP or is_vault(card.payload):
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
