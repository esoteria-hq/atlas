"""14-day persistent store-grouped shopping cart backed by `shopping_cart_items`."""

from __future__ import annotations

import base64
import binascii
import math
import re
import sqlite3
import uuid
from dataclasses import dataclass
from typing import Any, Literal, cast
from urllib.parse import urlsplit

from atlas.store.commerce_tracking import format_minor, normalize_currency, validate_http_url
from atlas.store.db import transaction

CART_TTL_SECONDS = 14 * 86400
MAX_IMAGE_DATA_BYTES = 200 * 1024

type CartItemStatus = Literal["active", "checking_out", "ordered", "removed"]
type CheckoutState = Literal["active", "checking_out", "ordered"]

_DATA_IMAGE_RE = re.compile(r"^data:image/(png|jpeg|webp);base64,([A-Za-z0-9+/=]+)$")
_CART_SELECT = (
    "SELECT id, session_id, store_name, store_domain, product_name, variant_label, "
    "product_url, unit_price_minor, currency, original_price_minor, quantity, "
    "image_data_url, status, created_at, updated_at, expires_at FROM shopping_cart_items"
)


class NoSuchCartItem(LookupError):
    """Raised when a requested cart item or store checkout target does not exist."""


@dataclass(frozen=True)
class CartItemInput:
    session_id: str
    store_name: str
    store_domain: str
    product_name: str
    product_url: str
    unit_price_minor: int
    variant_label: str = ""
    currency: str = "USD"
    original_price_minor: int = 0
    quantity: int = 1
    image_data_url: str = ""


@dataclass(frozen=True)
class CartItemRecord:
    id: str
    session_id: str
    store_name: str
    store_domain: str
    product_name: str
    variant_label: str
    product_url: str
    unit_price_minor: int
    currency: str
    price_display: str
    original_price_minor: int
    savings_display: str
    quantity: int
    line_total_display: str
    image_data_url: str
    status: CartItemStatus
    created_at: float
    updated_at: float
    expires_at: float
    days_remaining: int


@dataclass(frozen=True)
class CartStoreGroupRecord:
    store_name: str
    store_domain: str
    item_count: int
    subtotal_minor: int
    currency: str
    subtotal_display: str
    checking_out: bool
    items: list[CartItemRecord]


@dataclass(frozen=True)
class CartSnapshot:
    session_id: str
    total_count: int
    groups: list[CartStoreGroupRecord]


def validate_image_data_url(value: str) -> str:
    """Validate optional inline PNG/JPEG/WebP base64 image data URL up to 200 KB."""
    cleaned = value.strip()
    if not cleaned:
        return ""
    match = _DATA_IMAGE_RE.fullmatch(cleaned)
    if match is None:
        raise ValueError(
            "image_data_url must be a base64 data:image/(png|jpeg|webp);base64,... URL; "
            "remote http/https URLs and SVG images are refused."
        )
    try:
        decoded = base64.b64decode(match.group(2), validate=True)
    except (binascii.Error, ValueError) as error:
        raise ValueError("image_data_url contains invalid base64 image bytes.") from error
    if not decoded or len(decoded) > MAX_IMAGE_DATA_BYTES:
        raise ValueError(
            f"image_data_url decoded size must be between 1 and {MAX_IMAGE_DATA_BYTES} bytes."
        )
    return cleaned


def _normalize_domain(store_domain: str, product_url: str) -> str:
    cleaned = store_domain.strip().lower()
    if not cleaned:
        host = (urlsplit(product_url).hostname or "").lower()
        cleaned = host.removeprefix("www.")
    if not cleaned:
        raise ValueError("store_domain must not be empty.")
    return cleaned


def _days_remaining(expires_at: float, now: float) -> int:
    remaining = max(1, math.ceil((expires_at - now) / 86400))
    return min(14, remaining) if expires_at - now <= CART_TTL_SECONDS else remaining


def _item_from_row(row: tuple[Any, ...], *, now: float) -> CartItemRecord:
    unit_minor = int(row[7])
    currency = str(row[8])
    original_minor = int(row[9])
    quantity = int(row[10])
    expires_at = float(row[15])
    savings_minor = max(0, original_minor - unit_minor) * quantity
    return CartItemRecord(
        id=str(row[0]),
        session_id=str(row[1]),
        store_name=str(row[2]),
        store_domain=str(row[3]),
        product_name=str(row[4]),
        variant_label=str(row[5]),
        product_url=str(row[6]),
        unit_price_minor=unit_minor,
        currency=currency,
        price_display=format_minor(unit_minor, currency),
        original_price_minor=original_minor,
        savings_display=format_minor(savings_minor, currency) if savings_minor > 0 else "",
        quantity=quantity,
        line_total_display=format_minor(unit_minor * quantity, currency),
        image_data_url=str(row[11]),
        status=cast(CartItemStatus, str(row[12])),
        created_at=float(row[13]),
        updated_at=float(row[14]),
        expires_at=expires_at,
        days_remaining=_days_remaining(expires_at, now),
    )


def _prune_expired(database: sqlite3.Connection, session_id: str, *, now: float) -> None:
    has_expired = database.execute(
        "SELECT 1 FROM shopping_cart_items WHERE session_id = ? AND expires_at <= ? LIMIT 1",
        (session_id, now),
    ).fetchone()
    if has_expired is not None:
        with transaction(database):
            database.execute(
                "DELETE FROM shopping_cart_items WHERE session_id = ? AND expires_at <= ?",
                (session_id, now),
            )


def _require_text(value: str, label: str) -> str:
    cleaned = value.strip()
    if not cleaned:
        raise ValueError(f"{label} must not be empty.")
    return cleaned


def add_item(database: sqlite3.Connection, item: CartItemInput, *, now: float) -> CartItemRecord:
    """Add an item or merge into an active matching session+url+variant row, refreshing 14d TTL."""
    session_id = _require_text(item.session_id, "session_id")
    store_name = _require_text(item.store_name, "store_name")
    product_name = _require_text(item.product_name, "product_name")
    product_url = validate_http_url(item.product_url)
    store_domain = _normalize_domain(item.store_domain, product_url)
    variant_label = item.variant_label.strip()
    currency = normalize_currency(item.currency)
    image_data_url = validate_image_data_url(item.image_data_url)
    if item.unit_price_minor < 0 or item.original_price_minor < 0:
        raise ValueError("Cart prices must not be negative.")
    if item.quantity < 1:
        raise ValueError("Cart item quantity must be at least 1.")

    expires_at = now + CART_TTL_SECONDS
    with transaction(database):
        _prune_expired(database, session_id, now=now)
        existing = database.execute(
            f"{_CART_SELECT} WHERE session_id = ? AND product_url = ? "
            "AND variant_label = ? AND status = 'active'",
            (session_id, product_url, variant_label),
        ).fetchone()
        if existing is not None:
            item_id = str(existing[0])
            next_qty = int(existing[10]) + item.quantity
            next_image = image_data_url or str(existing[11])
            database.execute(
                "UPDATE shopping_cart_items SET store_name = ?, store_domain = ?, "
                "product_name = ?, unit_price_minor = ?, currency = ?, "
                "original_price_minor = ?, quantity = ?, image_data_url = ?, "
                "updated_at = ?, expires_at = ? WHERE id = ?",
                (
                    store_name,
                    store_domain,
                    product_name,
                    item.unit_price_minor,
                    currency,
                    item.original_price_minor,
                    next_qty,
                    next_image,
                    now,
                    expires_at,
                    item_id,
                ),
            )
        else:
            item_id = f"crt_{uuid.uuid4().hex[:12]}"
            database.execute(
                "INSERT INTO shopping_cart_items ("
                "id, session_id, store_name, store_domain, product_name, variant_label, "
                "product_url, unit_price_minor, currency, original_price_minor, quantity, "
                "image_data_url, status, created_at, updated_at, expires_at"
                ") VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'active', ?, ?, ?)",
                (
                    item_id,
                    session_id,
                    store_name,
                    store_domain,
                    product_name,
                    variant_label,
                    product_url,
                    item.unit_price_minor,
                    currency,
                    item.original_price_minor,
                    item.quantity,
                    image_data_url,
                    now,
                    now,
                    expires_at,
                ),
            )
        saved = database.execute(f"{_CART_SELECT} WHERE id = ?", (item_id,)).fetchone()
        assert saved is not None
        return _item_from_row(saved, now=now)


def list_cart(database: sqlite3.Connection, session_id: str, *, now: float) -> CartSnapshot:
    """Prune expired cart rows and return active/checking_out items grouped by store domain."""
    clean_session = session_id.strip()
    if not clean_session:
        return CartSnapshot(session_id="", total_count=0, groups=[])
    _prune_expired(database, clean_session, now=now)
    rows = database.execute(
        f"{_CART_SELECT} WHERE session_id = ? AND status IN ('active', 'checking_out') "
        "AND expires_at > ? ORDER BY created_at ASC, rowid ASC",
        (clean_session, now),
    ).fetchall()
    grouped: dict[tuple[str, str], list[CartItemRecord]] = {}
    for row in rows:
        record = _item_from_row(row, now=now)
        grouped.setdefault((record.store_domain, record.currency), []).append(record)
    groups = [
        CartStoreGroupRecord(
            store_name=items[0].store_name,
            store_domain=domain,
            item_count=sum(entry.quantity for entry in items),
            subtotal_minor=sum(entry.unit_price_minor * entry.quantity for entry in items),
            currency=currency,
            subtotal_display=format_minor(
                sum(entry.unit_price_minor * entry.quantity for entry in items), currency
            ),
            checking_out=any(entry.status == "checking_out" for entry in items),
            items=items,
        )
        for (domain, currency), items in grouped.items()
    ]
    return CartSnapshot(
        session_id=clean_session,
        total_count=sum(group.item_count for group in groups),
        groups=groups,
    )


def update_quantity(
    database: sqlite3.Connection, item_id: str, quantity: int, *, now: float
) -> CartSnapshot:
    """Update an item's quantity, removing it cleanly when quantity == 0."""
    if quantity < 0:
        raise ValueError("Cart item quantity must not be negative.")
    with transaction(database):
        row = database.execute(
            "SELECT session_id FROM shopping_cart_items "
            "WHERE id = ? AND status IN ('active', 'checking_out')",
            (item_id,),
        ).fetchone()
        if row is None:
            raise NoSuchCartItem(f"Cart item {item_id!r} was not found.")
        session_id = str(row[0])
        if quantity == 0:
            database.execute("DELETE FROM shopping_cart_items WHERE id = ?", (item_id,))
        else:
            database.execute(
                "UPDATE shopping_cart_items SET quantity = ?, updated_at = ?, expires_at = ? "
                "WHERE id = ?",
                (quantity, now, now + CART_TTL_SECONDS, item_id),
            )
    return list_cart(database, session_id, now=now)


def remove_item(database: sqlite3.Connection, item_id: str, *, now: float) -> CartSnapshot:
    """Remove a single active/checking_out item from its session cart."""
    with transaction(database):
        row = database.execute(
            "SELECT session_id FROM shopping_cart_items "
            "WHERE id = ? AND status IN ('active', 'checking_out')",
            (item_id,),
        ).fetchone()
        if row is None:
            raise NoSuchCartItem(f"Cart item {item_id!r} was not found.")
        session_id = str(row[0])
        database.execute("DELETE FROM shopping_cart_items WHERE id = ?", (item_id,))
    return list_cart(database, session_id, now=now)


def clear_cart(
    database: sqlite3.Connection, session_id: str, *, store_domain: str = "", now: float
) -> CartSnapshot:
    """Clear all active/checking_out cart items for a session or a single store domain."""
    clean_session = _require_text(session_id, "session_id")
    clean_domain = store_domain.strip().lower()
    with transaction(database):
        if clean_domain:
            database.execute(
                "DELETE FROM shopping_cart_items WHERE session_id = ? AND store_domain = ? "
                "AND status IN ('active', 'checking_out')",
                (clean_session, clean_domain),
            )
        else:
            database.execute(
                "DELETE FROM shopping_cart_items "
                "WHERE session_id = ? AND status IN ('active', 'checking_out')",
                (clean_session,),
            )
    return list_cart(database, clean_session, now=now)


def set_checkout_state(
    database: sqlite3.Connection,
    session_id: str,
    store_domain: str,
    *,
    state: CheckoutState,
    now: float,
) -> CartSnapshot:
    """Move a store group between active, checking_out, and ordered states."""
    clean_session = _require_text(session_id, "session_id")
    clean_domain = _require_text(store_domain, "store_domain").lower()
    with transaction(database):
        _prune_expired(database, clean_session, now=now)
        if state == "checking_out":
            has_items = database.execute(
                "SELECT 1 FROM shopping_cart_items WHERE session_id = ? AND store_domain = ? "
                "AND status IN ('active', 'checking_out') LIMIT 1",
                (clean_session, clean_domain),
            ).fetchone()
            if has_items is None:
                raise NoSuchCartItem(f"No active cart items for store {clean_domain!r}.")
            database.execute(
                "UPDATE shopping_cart_items SET status = 'checking_out', updated_at = ? "
                "WHERE session_id = ? AND store_domain = ? AND status = 'active'",
                (now, clean_session, clean_domain),
            )
        elif state == "active":
            database.execute(
                "UPDATE shopping_cart_items SET status = 'active', updated_at = ? "
                "WHERE session_id = ? AND store_domain = ? AND status = 'checking_out'",
                (now, clean_session, clean_domain),
            )
        else:
            database.execute(
                "UPDATE shopping_cart_items SET status = 'ordered', updated_at = ? "
                "WHERE session_id = ? AND store_domain = ? "
                "AND status IN ('active', 'checking_out')",
                (now, clean_session, clean_domain),
            )
    return list_cart(database, clean_session, now=now)
