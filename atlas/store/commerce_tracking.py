"""Persisted 4-stage delivery scan folding, commerce watches, and verified spend/savings log."""

from __future__ import annotations

import json
import sqlite3
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Literal, cast
from urllib.parse import urlsplit

from atlas.config import rep_timezone
from atlas.store.db import transaction

type ShipmentStage = Literal[
    "ordered", "shipped", "out_for_delivery", "delivered", "delayed", "cancelled"
]
type CommerceWatchKind = Literal["price_drop", "restock", "buy_then", "subscription_trial"]
type CommerceWatchStatus = Literal[
    "active", "paused", "paused_over_ceiling", "triggered", "completed", "expired"
]
type SpendEventKind = Literal[
    "order",
    "promo_code",
    "cheaper_store",
    "direct_booking",
    "price_match",
    "subscription_cancel",
    "refund",
]
type WatchEvaluationOutcome = Literal[
    "triggered",
    "paused_over_ceiling",
    "paused_seller_mismatch",
    "expired",
    "waiting",
    "inactive",
]

_DECIMALS = {
    **dict.fromkeys(
        (
            "BIF",
            "CLP",
            "DJF",
            "GNF",
            "ISK",
            "JPY",
            "KMF",
            "KRW",
            "PYG",
            "RWF",
            "UGX",
            "VND",
            "VUV",
            "XAF",
            "XOF",
            "XPF",
        ),
        0,
    ),
    **dict.fromkeys(("BHD", "IQD", "JOD", "KWD", "LYD", "OMR", "TND"), 3),
}
_SYMBOLS = {"USD": "$", "EUR": "€", "GBP": "£", "JPY": "¥"}
_SAVING_KINDS = (
    "promo_code",
    "cheaper_store",
    "direct_booking",
    "price_match",
    "subscription_cancel",
    "refund",
)
_MAX_FOLDED_UPDATES = 50


class NoSuchWatch(LookupError):
    """Raised when a requested commerce watch id does not exist."""


@dataclass(frozen=True)
class DeliveryInput:
    merchant: str
    order_number: str
    item_summary: str
    carrier: str
    tracking_url: str
    stage: ShipmentStage
    status_headline: str
    arrival_text: str = ""
    latest_scan: str = ""
    session_id: str = ""
    routine_id: str = ""


@dataclass(frozen=True)
class DeliveryRecord:
    id: str
    session_id: str
    routine_id: str
    merchant: str
    order_number: str
    item_summary: str
    carrier: str
    tracking_url: str
    stage: ShipmentStage
    status_headline: str
    arrival_text: str
    latest_scan: str
    previous_updates: list[str]
    superseded_count: int
    created_at: float
    updated_at: float


@dataclass(frozen=True)
class DeliveryUpsertOutcome:
    delivery: DeliveryRecord
    folded_previous: bool


@dataclass(frozen=True)
class WatchInput:
    kind: CommerceWatchKind
    title: str
    merchant: str
    product_url: str
    session_id: str = ""
    routine_id: str = ""
    target_price_minor: int = 0
    current_price_minor: int = 0
    ceiling_price_minor: int = 0
    currency: str = "USD"
    savings_minor: int = 0
    seller_lock: str = ""
    payment_card_id: str = ""
    renew_at: float = 0.0
    expires_at: float = 0.0
    last_note: str = ""


@dataclass(frozen=True)
class WatchRecord:
    id: str
    session_id: str
    routine_id: str
    kind: CommerceWatchKind
    title: str
    merchant: str
    product_url: str
    target_price_minor: int
    current_price_minor: int
    ceiling_price_minor: int
    currency: str
    target_display: str
    current_display: str
    ceiling_display: str
    savings_minor: int
    savings_display: str
    seller_lock: str
    payment_card_id: str
    renew_at: float
    status: CommerceWatchStatus
    last_checked_at: float
    last_note: str
    expires_at: float
    created_at: float
    updated_at: float


@dataclass(frozen=True)
class WatchObservation:
    """Observed offer state checked against a Buy then or watch rule."""

    price_minor: int
    seller: str
    in_stock: bool


@dataclass(frozen=True)
class WatchEvaluation:
    watch: WatchRecord
    outcome: WatchEvaluationOutcome
    reason: str
    should_notify_needs_you: bool = False
    can_proceed: bool = False


@dataclass(frozen=True)
class _WatchTransition:
    next_status: CommerceWatchStatus
    outcome: WatchEvaluationOutcome
    reason: str
    savings_minor: int
    notify_needs_you: bool = False
    can_proceed: bool = False


@dataclass(frozen=True)
class SpendEventInput:
    kind: SpendEventKind
    merchant: str
    item: str
    amount_minor: int
    currency: str = "USD"
    order_number: str = ""
    proof_url: str = ""
    approval_id: str = ""
    month_key: str = ""


@dataclass(frozen=True)
class SpendLogRecord:
    id: str
    month_key: str
    recorded_at: float
    kind: SpendEventKind
    merchant: str
    item: str
    amount_minor: int
    amount_display: str
    currency: str
    order_number: str
    proof_url: str
    approval_id: str


@dataclass(frozen=True)
class CommerceState:
    deliveries: list[DeliveryRecord]
    watches: list[WatchRecord]
    monthly_savings_minor: int
    monthly_savings_display: str


def format_minor(amount_minor: int, currency: str = "USD") -> str:
    """Format an integer minor-unit amount deterministically with ISO 4217 currency precision."""
    code = normalize_currency(currency)
    decimals = _DECIMALS.get(code, 2)
    whole = f"{abs(amount_minor) / 10**decimals:,.{decimals}f}"
    sign = "-" if amount_minor < 0 else ""
    symbol = _SYMBOLS.get(code)
    return f"{sign}{symbol}{whole}" if symbol else f"{sign}{whole} {code}"


def normalize_currency(currency: str) -> str:
    """Validate and uppercase a three-letter ISO 4217 currency code."""
    code = (currency or "USD").strip().upper()
    if len(code) != 3 or not code.isalpha():
        raise ValueError("Currency must be a three-letter ISO 4217 code such as USD or EUR.")
    return code


def validate_http_url(url: str, *, allow_empty: bool = False) -> str:
    """Require an http(s) URL with a valid hostname."""
    cleaned = url.strip()
    if not cleaned:
        if allow_empty:
            return ""
        raise ValueError("URL must be a non-empty http or https web address.")
    parts = urlsplit(cleaned)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ValueError("URL must be an http or https address with a hostname.")
    return cleaned


def _month_key_for(timestamp: float) -> str:
    zone = rep_timezone() or UTC
    return datetime.fromtimestamp(timestamp, zone).strftime("%Y-%m")


def _normalize_month_key(raw: str, *, now: float) -> str:
    cleaned = raw.strip()
    if not cleaned:
        return _month_key_for(now)
    if len(cleaned) == 6 and cleaned.isdigit():
        return f"{cleaned[:4]}-{cleaned[4:]}"
    if len(cleaned) == 7 and cleaned[4] == "-" and cleaned[:4].isdigit() and cleaned[5:].isdigit():
        return cleaned
    raise ValueError("Month key must be formatted as YYYY-MM or YYYYMM.")


def _delivery_from_row(row: tuple[Any, ...]) -> DeliveryRecord:
    raw_updates = str(row[12] or "[]")
    parsed_updates: object = json.loads(raw_updates)
    updates = (
        [str(item) for item in cast(list[object], parsed_updates)]
        if isinstance(parsed_updates, list)
        else []
    )
    return DeliveryRecord(
        id=str(row[0]),
        session_id=str(row[1]),
        routine_id=str(row[2]),
        merchant=str(row[3]),
        order_number=str(row[4]),
        item_summary=str(row[5]),
        carrier=str(row[6]),
        tracking_url=str(row[7]),
        stage=cast(ShipmentStage, str(row[8])),
        status_headline=str(row[9]),
        arrival_text=str(row[10]),
        latest_scan=str(row[11]),
        previous_updates=updates,
        superseded_count=int(row[13]),
        created_at=float(row[14]),
        updated_at=float(row[15]),
    )


def _watch_from_row(row: tuple[Any, ...]) -> WatchRecord:
    currency = str(row[10])
    target_minor = int(row[7])
    current_minor = int(row[8])
    ceiling_minor = int(row[9])
    savings_minor = int(row[11])
    return WatchRecord(
        id=str(row[0]),
        session_id=str(row[1]),
        routine_id=str(row[2]),
        kind=cast(CommerceWatchKind, str(row[3])),
        title=str(row[4]),
        merchant=str(row[5]),
        product_url=str(row[6]),
        target_price_minor=target_minor,
        current_price_minor=current_minor,
        ceiling_price_minor=ceiling_minor,
        currency=currency,
        target_display=format_minor(target_minor, currency) if target_minor > 0 else "",
        current_display=format_minor(current_minor, currency) if current_minor > 0 else "",
        ceiling_display=format_minor(ceiling_minor, currency) if ceiling_minor > 0 else "",
        savings_minor=savings_minor,
        savings_display=format_minor(savings_minor, currency) if savings_minor > 0 else "",
        seller_lock=str(row[12]),
        payment_card_id=str(row[13]),
        renew_at=float(row[14]),
        status=cast(CommerceWatchStatus, str(row[15])),
        last_checked_at=float(row[16]),
        last_note=str(row[17]),
        expires_at=float(row[18]),
        created_at=float(row[19]),
        updated_at=float(row[20]),
    )


def _folded_summary(stage: str, headline: str, scan: str) -> str:
    base = f"{stage} · {headline}"
    return f"{base} ({scan})" if scan else base


def _require_non_empty(value: str, label: str) -> str:
    cleaned = value.strip()
    if not cleaned:
        raise ValueError(f"{label} must not be empty.")
    return cleaned


_DELIVERY_SELECT = (
    "SELECT id, session_id, routine_id, merchant, order_number, item_summary, carrier, "
    "tracking_url, stage, status_headline, arrival_text, latest_scan, previous_updates_json, "
    "superseded_count, created_at, updated_at FROM commerce_deliveries"
)
_WATCH_SELECT = (
    "SELECT id, session_id, routine_id, kind, title, merchant, product_url, target_price_minor, "
    "current_price_minor, ceiling_price_minor, currency, savings_minor, seller_lock, "
    "payment_card_id, renew_at, status, last_checked_at, last_note, expires_at, created_at, "
    "updated_at FROM commerce_watches"
)


def upsert_delivery(
    database: sqlite3.Connection, item: DeliveryInput, *, now: float
) -> DeliveryUpsertOutcome:
    """Insert or update a shipment by (merchant, order_number), folding superseded scan lines."""
    merchant = _require_non_empty(item.merchant, "merchant")
    order_number = _require_non_empty(item.order_number, "order_number")
    item_summary = _require_non_empty(item.item_summary, "item_summary")
    carrier = _require_non_empty(item.carrier, "carrier")
    tracking_url = validate_http_url(item.tracking_url)
    headline = _require_non_empty(item.status_headline, "status_headline")
    arrival = item.arrival_text.strip()
    scan = item.latest_scan.strip()

    with transaction(database):
        existing_row = database.execute(
            f"{_DELIVERY_SELECT} WHERE merchant = ? AND order_number = ?",
            (merchant, order_number),
        ).fetchone()
        if existing_row is None:
            delivery_id = f"del_{uuid.uuid4().hex[:12]}"
            database.execute(
                "INSERT INTO commerce_deliveries ("
                "id, session_id, routine_id, merchant, order_number, item_summary, carrier, "
                "tracking_url, stage, status_headline, arrival_text, latest_scan, "
                "previous_updates_json, superseded_count, created_at, updated_at"
                ") VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, '[]', 0, ?, ?)",
                (
                    delivery_id,
                    item.session_id.strip(),
                    item.routine_id.strip(),
                    merchant,
                    order_number,
                    item_summary,
                    carrier,
                    tracking_url,
                    item.stage,
                    headline,
                    arrival,
                    scan,
                    now,
                    now,
                ),
            )
            created_row = database.execute(
                f"{_DELIVERY_SELECT} WHERE id = ?", (delivery_id,)
            ).fetchone()
            assert created_row is not None
            return DeliveryUpsertOutcome(
                delivery=_delivery_from_row(created_row), folded_previous=False
            )

        existing = _delivery_from_row(existing_row)
        changed = (
            item.stage != existing.stage
            or headline != existing.status_headline
            or (bool(scan) and scan != existing.latest_scan)
        )
        updates = list(existing.previous_updates)
        superseded = existing.superseded_count
        if changed:
            prior = _folded_summary(existing.stage, existing.status_headline, existing.latest_scan)
            updates = [prior, *(entry for entry in updates if entry != prior)][:_MAX_FOLDED_UPDATES]
            superseded += 1
        next_scan = scan or ("" if changed else existing.latest_scan)
        database.execute(
            "UPDATE commerce_deliveries SET "
            "session_id = ?, routine_id = ?, item_summary = ?, carrier = ?, tracking_url = ?, "
            "stage = ?, status_headline = ?, arrival_text = ?, latest_scan = ?, "
            "previous_updates_json = ?, superseded_count = ?, updated_at = ? WHERE id = ?",
            (
                item.session_id.strip() or existing.session_id,
                item.routine_id.strip() or existing.routine_id,
                item_summary,
                carrier,
                tracking_url,
                item.stage,
                headline,
                arrival,
                next_scan,
                json.dumps(updates, ensure_ascii=False),
                superseded,
                now,
                existing.id,
            ),
        )
        updated_row = database.execute(
            f"{_DELIVERY_SELECT} WHERE id = ?", (existing.id,)
        ).fetchone()
        assert updated_row is not None
        return DeliveryUpsertOutcome(
            delivery=_delivery_from_row(updated_row), folded_previous=changed
        )


def _fetch_watch(database: sqlite3.Connection, watch_id: str) -> WatchRecord:
    row = database.execute(f"{_WATCH_SELECT} WHERE id = ?", (watch_id,)).fetchone()
    if row is None:
        raise NoSuchWatch(f"No commerce watch named {watch_id!r}.")
    return _watch_from_row(row)


def create_watch(database: sqlite3.Connection, item: WatchInput, *, now: float) -> WatchRecord:
    """Create a price drop, restock, Buy then, or trial watch."""
    title = _require_non_empty(item.title, "title")
    merchant = _require_non_empty(item.merchant, "merchant")
    product_url = validate_http_url(item.product_url)
    currency = normalize_currency(item.currency)
    if item.target_price_minor < 0 or item.current_price_minor < 0 or item.ceiling_price_minor < 0:
        raise ValueError("Watch prices must not be negative.")
    if item.savings_minor < 0:
        raise ValueError("Watch savings must not be negative.")
    if item.kind == "buy_then" and item.ceiling_price_minor <= 0:
        raise ValueError("Buy then watches require a positive ceiling_price_minor.")

    watch_id = f"wat_{uuid.uuid4().hex[:12]}"
    with transaction(database):
        database.execute(
            "INSERT INTO commerce_watches ("
            "id, session_id, routine_id, kind, title, merchant, product_url, "
            "target_price_minor, current_price_minor, ceiling_price_minor, currency, "
            "savings_minor, seller_lock, payment_card_id, renew_at, status, "
            "last_checked_at, last_note, expires_at, created_at, updated_at"
            ") VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'active', 0.0, ?, ?, ?, ?)",
            (
                watch_id,
                item.session_id.strip(),
                item.routine_id.strip(),
                item.kind,
                title,
                merchant,
                product_url,
                item.target_price_minor,
                item.current_price_minor,
                item.ceiling_price_minor,
                currency,
                item.savings_minor,
                item.seller_lock.strip(),
                item.payment_card_id.strip(),
                item.renew_at,
                item.last_note.strip(),
                item.expires_at,
                now,
                now,
            ),
        )
        return _fetch_watch(database, watch_id)


def toggle_watch(
    database: sqlite3.Connection, watch_id: str, *, active: bool, now: float
) -> WatchRecord:
    """Pause or resume a commerce watch, refusing to resume an expired watch."""
    with transaction(database):
        watch = _fetch_watch(database, watch_id)
        if active and watch.expires_at > 0 and watch.expires_at <= now:
            database.execute(
                "UPDATE commerce_watches SET status = 'expired', updated_at = ? WHERE id = ?",
                (now, watch_id),
            )
            raise ValueError("Cannot resume an expired watch.")
        if active and watch.status == "expired":
            raise ValueError("Cannot resume an expired watch.")
        next_status: CommerceWatchStatus = "active" if active else "paused"
        database.execute(
            "UPDATE commerce_watches SET status = ?, updated_at = ? WHERE id = ?",
            (next_status, now, watch_id),
        )
        return _fetch_watch(database, watch_id)


def delete_watch(database: sqlite3.Connection, watch_id: str) -> str:
    """Delete a commerce watch by id."""
    with transaction(database):
        _fetch_watch(database, watch_id)
        database.execute("DELETE FROM commerce_watches WHERE id = ?", (watch_id,))
    return watch_id


def _decide_watch_transition(
    watch: WatchRecord, observation: WatchObservation, *, now: float
) -> _WatchTransition:
    if watch.expires_at > 0 and watch.expires_at <= now:
        return _WatchTransition(
            "expired",
            "expired",
            "Watch expired before matching conditions.",
            watch.savings_minor,
        )
    seller = observation.seller.strip()
    if watch.seller_lock and seller.lower() != watch.seller_lock.lower():
        return _WatchTransition(
            "paused_over_ceiling",
            "paused_seller_mismatch",
            f"Paused: seller {seller or 'unknown'} does not match {watch.seller_lock} lock",
            watch.savings_minor,
            notify_needs_you=True,
        )
    if watch.ceiling_price_minor > 0 and observation.price_minor > watch.ceiling_price_minor:
        obs_display = format_minor(observation.price_minor, watch.currency)
        ceil_display = format_minor(watch.ceiling_price_minor, watch.currency)
        return _WatchTransition(
            "paused_over_ceiling",
            "paused_over_ceiling",
            f"Paused: {obs_display} exceeds {ceil_display} limit",
            watch.savings_minor,
            notify_needs_you=True,
        )
    if not observation.in_stock:
        return _WatchTransition(
            "active", "waiting", "Out of stock; still watching.", watch.savings_minor
        )
    if watch.target_price_minor > 0 and observation.price_minor > watch.target_price_minor:
        target_display = format_minor(watch.target_price_minor, watch.currency)
        return _WatchTransition(
            "active", "waiting", f"Still above {target_display} target.", watch.savings_minor
        )
    savings = watch.savings_minor
    if watch.current_price_minor > observation.price_minor:
        savings = max(savings, watch.current_price_minor - observation.price_minor)
    obs_display = format_minor(observation.price_minor, watch.currency)
    return _WatchTransition(
        "triggered",
        "triggered",
        f"Matched at {obs_display} from {seller or watch.merchant}; approve in Needs you.",
        savings,
        notify_needs_you=True,
        can_proceed=True,
    )


def evaluate_buy_then_watch(
    database: sqlite3.Connection,
    watch_id: str,
    observation: WatchObservation,
    *,
    now: float,
) -> WatchEvaluation:
    """Enforce ceiling price, single-seller lock, and expiry for a Buy then or price watch."""
    if observation.price_minor < 0:
        raise ValueError("Observed price must not be negative.")
    watch = _fetch_watch(database, watch_id)
    if watch.status != "active" and not (watch.expires_at > 0 and watch.expires_at <= now):
        return WatchEvaluation(
            watch=watch, outcome="inactive", reason=f"Watch is currently {watch.status}."
        )
    transition = _decide_watch_transition(watch, observation, now=now)
    price_to_store = (
        watch.current_price_minor if transition.outcome == "expired" else observation.price_minor
    )
    with transaction(database):
        database.execute(
            "UPDATE commerce_watches SET status = ?, current_price_minor = ?, savings_minor = ?, "
            "last_checked_at = ?, last_note = ?, updated_at = ? WHERE id = ?",
            (
                transition.next_status,
                price_to_store,
                transition.savings_minor,
                now,
                transition.reason,
                now,
                watch.id,
            ),
        )
        updated = _fetch_watch(database, watch.id)
    return WatchEvaluation(
        watch=updated,
        outcome=transition.outcome,
        reason=transition.reason,
        should_notify_needs_you=transition.notify_needs_you,
        can_proceed=transition.can_proceed,
    )


def record_spend_event(
    database: sqlite3.Connection, event: SpendEventInput, *, now: float
) -> SpendLogRecord:
    """Record an order spend or verified commerce saving in commerce_spend_log."""
    merchant = _require_non_empty(event.merchant, "merchant")
    item = _require_non_empty(event.item, "item")
    if event.amount_minor <= 0:
        raise ValueError("Spend or saving amount_minor must be positive.")
    currency = normalize_currency(event.currency)
    proof_url = validate_http_url(event.proof_url, allow_empty=True)
    month_key = _normalize_month_key(event.month_key, now=now)
    entry_id = f"spd_{uuid.uuid4().hex[:12]}"

    with transaction(database):
        database.execute(
            "INSERT INTO commerce_spend_log ("
            "id, month_key, recorded_at, kind, merchant, item, amount_minor, currency, "
            "order_number, proof_url, approval_id"
            ") VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                entry_id,
                month_key,
                now,
                event.kind,
                merchant,
                item,
                event.amount_minor,
                currency,
                event.order_number.strip(),
                proof_url,
                event.approval_id.strip(),
            ),
        )
    return SpendLogRecord(
        id=entry_id,
        month_key=month_key,
        recorded_at=now,
        kind=event.kind,
        merchant=merchant,
        item=item,
        amount_minor=event.amount_minor,
        amount_display=format_minor(event.amount_minor, currency),
        currency=currency,
        order_number=event.order_number.strip(),
        proof_url=proof_url,
        approval_id=event.approval_id.strip(),
    )


def _monthly_savings_summary(
    database: sqlite3.Connection, *, month_key: str = "", now: float
) -> tuple[int, str]:
    resolved_month = _normalize_month_key(month_key, now=now)
    placeholders = ",".join("?" for _ in _SAVING_KINDS)
    rows = database.execute(
        f"SELECT currency, COALESCE(SUM(amount_minor), 0) FROM commerce_spend_log "
        f"WHERE month_key = ? AND kind IN ({placeholders}) "
        "GROUP BY currency ORDER BY currency",
        (resolved_month, *_SAVING_KINDS),
    ).fetchall()
    if not rows:
        return 0, format_minor(0, "USD")
    totals = [(str(row[0]), int(row[1])) for row in rows if int(row[1]) > 0]
    if not totals:
        return 0, format_minor(0, "USD")
    usd = next((total for cur, total in totals if cur == "USD"), None)
    primary_minor = usd if usd is not None else totals[0][1]
    display = " + ".join(format_minor(total, cur) for cur, total in totals)
    return primary_minor, display


def monthly_savings_minor(database: sqlite3.Connection, *, month_key: str = "", now: float) -> int:
    """Total verified commerce savings in minor units for the requested or current month."""
    total, _ = _monthly_savings_summary(database, month_key=month_key, now=now)
    return total


def spend_log_entries(
    database: sqlite3.Connection, *, month_key: str = "", now: float = 0.0, limit: int = 100
) -> list[SpendLogRecord]:
    """List spend and saving ledger rows newest first, optionally filtered by month_key."""
    resolved = _normalize_month_key(month_key, now=now) if month_key or now > 0 else ""
    where = "WHERE month_key = ?" if resolved else ""
    params: tuple[object, ...] = (resolved, limit) if resolved else (limit,)
    rows = database.execute(
        "SELECT id, month_key, recorded_at, kind, merchant, item, amount_minor, currency, "
        f"order_number, proof_url, approval_id FROM commerce_spend_log {where} "
        "ORDER BY recorded_at DESC, rowid DESC LIMIT ?",
        params,
    ).fetchall()
    return [
        SpendLogRecord(
            id=str(row[0]),
            month_key=str(row[1]),
            recorded_at=float(row[2]),
            kind=cast(SpendEventKind, str(row[3])),
            merchant=str(row[4]),
            item=str(row[5]),
            amount_minor=int(row[6]),
            amount_display=format_minor(int(row[6]), str(row[7])),
            currency=str(row[7]),
            order_number=str(row[8]),
            proof_url=str(row[9]),
            approval_id=str(row[10]),
        )
        for row in rows
    ]


def list_state(database: sqlite3.Connection, *, session_id: str = "", now: float) -> CommerceState:
    """Return active-first deliveries, watches, and this month's verified savings."""
    if now > 0:
        has_expired = database.execute(
            "SELECT 1 FROM commerce_watches "
            "WHERE status = 'active' AND expires_at > 0 AND expires_at <= ? LIMIT 1",
            (now,),
        ).fetchone()
        if has_expired is not None:
            with transaction(database):
                database.execute(
                    "UPDATE commerce_watches SET status = 'expired', updated_at = ?, "
                    "last_note = CASE WHEN last_note = '' THEN 'Watch expired.' ELSE last_note END "
                    "WHERE status = 'active' AND expires_at > 0 AND expires_at <= ?",
                    (now, now),
                )

    session_filter = session_id.strip()
    where = "WHERE session_id = ?" if session_filter else ""
    filter_params: tuple[object, ...] = (session_filter,) if session_filter else ()
    delivery_rows = database.execute(
        f"{_DELIVERY_SELECT} {where} "
        "ORDER BY CASE WHEN stage IN ('delivered', 'cancelled') THEN 1 ELSE 0 END, "
        "updated_at DESC, created_at DESC, id ASC",
        filter_params,
    ).fetchall()
    watch_rows = database.execute(
        f"{_WATCH_SELECT} {where} "
        "ORDER BY CASE status WHEN 'triggered' THEN 0 WHEN 'active' THEN 1 "
        "WHEN 'paused_over_ceiling' THEN 2 WHEN 'paused' THEN 3 WHEN 'completed' THEN 4 "
        "ELSE 5 END, updated_at DESC, id ASC",
        filter_params,
    ).fetchall()
    savings_minor, savings_display = _monthly_savings_summary(database, now=now)
    return CommerceState(
        deliveries=[_delivery_from_row(row) for row in delivery_rows],
        watches=[_watch_from_row(row) for row in watch_rows],
        monthly_savings_minor=savings_minor,
        monthly_savings_display=savings_display,
    )
