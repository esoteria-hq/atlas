"""Purchase cards (`finance.buy` on the wire): something bought on a checkout Atlas filled on its
cloud computer, paid with the user's Ramp Agent Card or a card in their Link wallet (`provider`).

Ramp asks nobody, so a Ramp purchase waits for the user's Buy in Atlas
(docs/adr/2026-10-12-every-finance-change-waits-for-a-finance-card.md).
"""

import json
import re
import sqlite3
from dataclasses import dataclass
from typing import Any, Literal, cast

from atlas.approvals import card_worth, purchase_totals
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


@dataclass(frozen=True)
class UnconfirmedStoreOrder:
    """An earlier checkout at the same store whose payment outcome was never confirmed."""

    card_id: str
    store_key: str
    merchant: str
    item: str
    amount_display: str
    lines: tuple[str, ...]
    store_url: str
    checkout_url: str
    status: Literal["unknown", "sending"]
    problem: str | None = None


def store_key(*, merchant_url: str = "", checkout_url: str = "", merchant: str = "") -> str:
    """Normalized store key for matching orders at the same store: `merchant_url`'s store domain
    first, then `checkout_url`'s store domain, else normalized merchant name."""
    if domain := purchase_totals.store_domain(merchant_url):
        return domain
    if domain := purchase_totals.store_domain(checkout_url):
        return domain
    return " ".join(merchant.strip().casefold().split())


def double_pay_blocked(order: UnconfirmedStoreOrder) -> str:
    """Plain `Status: blocked` refusal carrying the earlier unconfirmed order's summary so the
    agent checks whether it went through before asking the user to pay again."""
    lines_summary = ", ".join(order.lines) if order.lines else order.item
    places = [
        part
        for part in (
            f"store {order.store_url}" if order.store_url else "",
            f"checkout {order.checkout_url}"
            if order.checkout_url and order.checkout_url != order.store_url
            else "",
        )
        if part
    ]
    where = f"; {'; '.join(places)}" if places else ""
    return (
        "Status: blocked\n"
        f"An earlier checkout at {order.merchant} wasn't confirmed (card {order.card_id}),"
        " so Atlas didn't start another payment.\n"
        f"Earlier order: {lines_summary}; total {order.amount_display}{where}.\n"
        "Check whether that earlier payment went through on the store or card activity before"
        f" asking the user to pay again. {NOTHING_CHARGED}"
    )


@dataclass(frozen=True)
class StoreOrderQuery:
    """Store identity and session/task scope for checking an earlier unconfirmed checkout."""

    session_id: str
    merchant: str = ""
    merchant_url: str = ""
    checkout_url: str = ""
    task_id: str | None = None
    exclude_card_id: str | None = None


def unconfirmed_store_order_for_card(
    database: sqlite3.Connection,
    card: Card,
    *,
    task_id: str | None = None,
) -> UnconfirmedStoreOrder | None:
    """Return an earlier unconfirmed checkout at the same store for `card`'s session/task."""
    if card.kind != "finance.buy":
        return None
    payload = card.payload
    checkout = payload.get("checkout")
    checkout_obj = cast(JsonObject, checkout) if isinstance(checkout, dict) else {}
    resolved_task = task_id or (
        str(checkout_obj["task_id"]) if isinstance(checkout_obj.get("task_id"), str) else None
    )
    if resolved_task is None:
        row = database.execute(
            "SELECT task_id FROM action_reviews WHERE card_id = ?", (card.id,)
        ).fetchone()
        if row is not None and isinstance(row[0], str):
            resolved_task = row[0]
    return unconfirmed_store_order(
        database,
        StoreOrderQuery(
            session_id=card.session_id,
            merchant=str(payload.get("merchant") or ""),
            merchant_url=str(payload.get("merchant_url") or ""),
            checkout_url=str(checkout_obj.get("url") or ""),
            task_id=resolved_task,
            exclude_card_id=card.id,
        ),
    )


def unconfirmed_store_order(
    database: sqlite3.Connection,
    query: StoreOrderQuery,
) -> UnconfirmedStoreOrder | None:
    """Look up the newest earlier unconfirmed (`unknown` or in-flight `sending`) checkout at the
    same normalized store within the same session/task tree; confirmed, declined, dismissed, and
    pending orders never block."""
    target = store_key(
        merchant_url=query.merchant_url,
        checkout_url=query.checkout_url,
        merchant=query.merchant,
    )
    if not target:
        return None
    scope_sessions, scope_tasks = _scope_sessions_and_tasks(
        database, query.session_id, query.task_id
    )
    rows = _unconfirmed_rows(database, scope_sessions, scope_tasks, query.exclude_card_id)
    for row in rows:
        matched = _match_unconfirmed_row(row, target)
        if matched is not None:
            return matched
    return None


def _unconfirmed_rows(
    database: sqlite3.Connection,
    scope_sessions: list[str],
    scope_tasks: list[str],
    exclude_card_id: str | None,
) -> list[tuple[object, ...]]:
    session_marks = ", ".join("?" for _ in scope_sessions)
    clauses = [f"session_id IN ({session_marks})"]
    params: list[object] = [*scope_sessions]
    if scope_tasks:
        task_marks = ", ".join("?" for _ in scope_tasks)
        clauses.append(
            f"id IN (SELECT card_id FROM action_reviews WHERE task_id IN ({task_marks}))"
        )
        params.extend(scope_tasks)
    exclude_sql = ""
    if exclude_card_id is not None:
        exclude_sql = " AND id != ?"
        params.append(exclude_card_id)
    return database.execute(
        "SELECT id, payload, status, problem FROM approvals"
        " WHERE kind = 'finance.buy' AND status IN ('unknown', 'sending')"
        f" AND ({' OR '.join(clauses)}){exclude_sql}"
        " ORDER BY COALESCE(decided_at, created_at) DESC, rowid DESC",
        params,
    ).fetchall()


def _match_unconfirmed_row(
    row: tuple[object, ...],
    target: str,
) -> UnconfirmedStoreOrder | None:
    card_id, raw_payload, status, problem = row
    try:
        payload = cast(JsonObject, json.loads(str(raw_payload)))
    except ValueError:
        return None
    checkout = payload.get("checkout")
    checkout_obj = cast(JsonObject, checkout) if isinstance(checkout, dict) else {}
    order_store_url = str(payload.get("merchant_url") or "")
    order_checkout_url = str(checkout_obj.get("url") or "")
    order_merchant = str(payload.get("merchant") or "")
    if (
        store_key(
            merchant_url=order_store_url,
            checkout_url=order_checkout_url,
            merchant=order_merchant,
        )
        != target
    ):
        return None
    return _as_unconfirmed_order(
        card_id=str(card_id),
        matched_store=target,
        payload=payload,
        status=cast(Literal["unknown", "sending"], str(status)),
        problem=str(problem) if problem is not None else None,
    )


def _scope_sessions_and_tasks(
    database: sqlite3.Connection, session_id: str, task_id: str | None
) -> tuple[list[str], list[str]]:
    seen_sessions: set[str] = {session_id}
    seed_tasks = _seed_tasks(database, session_id, task_id)
    roots = _walk_to_roots(database, seed_tasks, seen_sessions)
    all_tasks = seed_tasks | roots
    _expand_descendants(database, all_tasks, seen_sessions)
    return sorted(seen_sessions), sorted(all_tasks)


def _seed_tasks(database: sqlite3.Connection, session_id: str, task_id: str | None) -> set[str]:
    seeded: set[str] = {task_id} if task_id else set()
    rows = database.execute("SELECT id FROM tasks WHERE session_id = ?", (session_id,)).fetchall()
    seeded.update(str(row[0]) for row in rows if isinstance(row[0], str))
    return seeded


def _walk_to_roots(
    database: sqlite3.Connection, seed_tasks: set[str], seen_sessions: set[str]
) -> set[str]:
    roots: set[str] = set()
    for tid in seed_tasks:
        current: str | None = tid
        visited: set[str] = set()
        while current and current not in visited:
            visited.add(current)
            row = database.execute(
                "SELECT parent_id, session_id FROM tasks WHERE id = ?", (current,)
            ).fetchone()
            if row is None:
                break
            if isinstance(row[1], str) and row[1]:
                seen_sessions.add(row[1])
            if not row[0]:
                roots.add(current)
                break
            current = str(row[0])
    return roots


def _expand_descendants(
    database: sqlite3.Connection, all_tasks: set[str], seen_sessions: set[str]
) -> None:
    frontier = list(all_tasks)
    while frontier:
        marks = ", ".join("?" for _ in frontier)
        children = database.execute(
            f"SELECT id, session_id FROM tasks WHERE parent_id IN ({marks})", frontier
        ).fetchall()
        next_frontier: list[str] = []
        for child_id, child_session in children:
            if isinstance(child_session, str) and child_session:
                seen_sessions.add(child_session)
            if isinstance(child_id, str) and child_id not in all_tasks:
                all_tasks.add(child_id)
                next_frontier.append(child_id)
        frontier = next_frontier


def _as_unconfirmed_order(
    *,
    card_id: str,
    matched_store: str,
    payload: JsonObject,
    status: Literal["unknown", "sending"],
    problem: str | None,
) -> UnconfirmedStoreOrder:
    checkout = payload.get("checkout")
    checkout_url = (
        str(cast(JsonObject, checkout).get("url") or "") if isinstance(checkout, dict) else ""
    )
    amount = payload.get("amount")
    amount_display = (
        str(cast(JsonObject, amount).get("display") or "") if isinstance(amount, dict) else ""
    )
    item = str(payload.get("item") or "")
    formatted_lines: list[str] = []
    raw_lines = payload.get("line_items")
    if isinstance(raw_lines, list):
        for raw in cast(list[object], raw_lines):
            if not isinstance(raw, dict):
                continue
            line = cast(JsonObject, raw)
            name = str(line.get("name") or "").strip()
            qty = line.get("quantity", 1)
            unit = line.get("unit_amount")
            unit_display = (
                str(cast(JsonObject, unit).get("display") or "") if isinstance(unit, dict) else ""
            )
            if name:
                price = f" ({unit_display})" if unit_display else ""
                formatted_lines.append(f"{qty} x {name}{price}")
    return UnconfirmedStoreOrder(
        card_id=card_id,
        store_key=matched_store,
        merchant=str(payload.get("merchant") or matched_store),
        item=item,
        amount_display=amount_display,
        lines=tuple(formatted_lines),
        store_url=str(payload.get("merchant_url") or ""),
        checkout_url=checkout_url,
        status=status,
        problem=problem,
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
