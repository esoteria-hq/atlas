"""Official no-key prediction-market metadata; prices remain dated source observations."""

import json
import re
from decimal import Decimal, InvalidOperation
from typing import Any, cast

import httpx

from atlas.integrations.errors import ProviderError
from atlas.integrations.research_http import read_json


def numeric_id(value: object) -> str:
    if not isinstance(value, str | int) or isinstance(value, bool):
        raise ValueError("Use a numeric public event, market or token ID.")
    result = str(value)
    if not re.fullmatch(r"[0-9]{1,80}", result):
        raise ValueError("Use a numeric public event, market or token ID.")
    return result


def _array(raw: object) -> list[Any]:
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError:
            raise ValueError("Malformed market outcome mapping.") from None
    if not isinstance(raw, list):
        raise ValueError("Malformed market outcome mapping.")
    values = cast(list[Any], raw)
    if len(values) > 100:
        raise ValueError("Malformed or oversized market outcome mapping.")
    return values


def _metadata(raw: dict[str, Any]) -> dict[str, Any]:
    fields = {
        "title": "title",
        "question": "question",
        "description": "description",
        "active": "active",
        "closed": "closed",
        "archived": "archived",
        "startDate": "start_at",
        "endDate": "end_at",
        "updatedAt": "updated_at",
        "liquidity": "liquidity",
        "volume": "volume",
        "resolutionSource": "resolution_source",
        "umaResolutionStatus": "resolution_status",
        "enableOrderBook": "order_book_enabled",
    }
    return {target: raw[source] for source, target in fields.items() if source in raw}


def market(raw: object) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise ValueError("Malformed market metadata.")
    raw = cast(dict[str, Any], raw)
    identifier = numeric_id(raw.get("id"))
    condition = raw.get("conditionId")
    if not isinstance(condition, str) or not re.fullmatch(r"0x[0-9a-fA-F]{64}", condition):
        raise ValueError("Malformed market condition ID.")
    names, prices, tokens = (
        _array(raw.get(key)) for key in ("outcomes", "outcomePrices", "clobTokenIds")
    )
    if not names or len(names) != len(prices) or len(names) != len(tokens):
        raise ValueError("Inconsistent market outcome mapping.")
    for price in prices:
        try:
            number = Decimal(str(price))
        except InvalidOperation:
            raise ValueError("Malformed market outcome price.") from None
        if not number.is_finite() or not 0 <= number <= 1:
            raise ValueError("Malformed market outcome price.")
    outcomes = [
        {"name": str(name), "token_id": numeric_id(token), "price": str(price)}
        for name, price, token in zip(names, prices, tokens, strict=True)
    ]
    return {"id": identifier, "condition_id": condition, "outcomes": outcomes, **_metadata(raw)}


def event(raw: object) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise ValueError("Malformed event metadata.")
    raw = cast(dict[str, Any], raw)
    slug = raw.get("slug")
    if not isinstance(slug, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,250}", slug):
        raise ValueError("Malformed public event slug.")
    items = raw.get("markets", [])
    if not isinstance(items, list):
        raise ValueError("Malformed event market list.")
    items = cast(list[Any], items)
    markets: list[dict[str, Any]] = []
    problems: list[str] = []
    for item in items[:50]:
        try:
            markets.append(market(item))
        except ValueError as error:
            problems.append(str(error))
    return {
        "id": numeric_id(raw.get("id")),
        "url": "https://polymarket.com/event/" + slug,
        "markets": markets,
        "problems": problems,
        "markets_truncated": len(items) > 50,
        **_metadata(raw),
    }


async def events(http: httpx.AsyncClient, limit: int, offset: int) -> dict[str, Any]:
    raw = await read_json(
        http,
        "https://gamma-api.polymarket.com/events",
        params={
            "limit": limit,
            "offset": offset,
            "active": "true",
            "closed": "false",
            "order": "volume24hr",
            "ascending": "false",
        },
    )
    if not isinstance(raw, list):
        raise ProviderError("failed", "Polymarket did not return an event list.")
    raw = cast(list[Any], raw)
    items: list[dict[str, Any]] = []
    problems: list[str] = []
    for item in raw[:limit]:
        try:
            items.append(event(item))
        except ValueError as error:
            problems.append(str(error))
    return {
        "events": items,
        "problems": problems,
        "next_cursor": str(offset + limit) if len(raw) >= limit else None,
        "coverage": "One bounded discovery page, busiest by 24-hour volume first. "
        "Market price is not a verified fact; "
        "updated_at is the provider timestamp, not a guarantee of current pricing or resolution.",
    }


async def detail(http: httpx.AsyncClient, kind: str, identifier: str) -> dict[str, Any]:
    if kind not in {"event", "market"}:
        raise ValueError("Choose event or market; these IDs are distinct.")
    identifier = numeric_id(identifier)
    raw = await read_json(http, f"https://gamma-api.polymarket.com/{kind}s/{identifier}")
    result = event(raw) if kind == "event" else market(raw)
    if result["id"] != identifier:
        raise ProviderError("failed", "Polymarket returned inconsistent source identity.")
    return {
        kind: result,
        "coverage": "Metadata and outcome prices are provider observations, "
        "not a verified fact. Inspect resolution_status; closed alone does not prove resolution.",
    }


async def book(
    http: httpx.AsyncClient, market_id: str, token_id: str, now: float, limit: int
) -> dict[str, Any]:
    from datetime import UTC, datetime
    from decimal import Decimal, InvalidOperation

    token_id = numeric_id(token_id)
    metadata = (await detail(http, "market", market_id))["market"]
    if token_id not in {outcome["token_id"] for outcome in metadata["outcomes"]}:
        raise ValueError("Select an outcome token belonging to this market.")
    base = {
        "market_id": metadata["id"],
        "token_id": token_id,
        "condition_id": metadata["condition_id"],
        "closed": metadata.get("closed"),
        "resolution_status": metadata.get("resolution_status"),
        "coverage": "Dated order-book snapshots are market evidence, not verified facts.",
    }
    if metadata.get("order_book_enabled") is False:
        return {
            **base,
            "availability": "unavailable",
            "reason": "Order book disabled for this market.",
        }
    try:
        raw = await read_json(
            http, "https://clob.polymarket.com/book", params={"token_id": token_id}
        )
    except ProviderError as error:
        if error.status == 404:
            return {
                **base,
                "availability": "unavailable",
                "reason": "No order book exists for this token.",
            }
        raise
    if not isinstance(raw, dict):
        raise ProviderError("failed", "Malformed order-book response.")
    raw = cast(dict[str, Any], raw)
    if raw.get("asset_id") != token_id or raw.get("market") != metadata["condition_id"]:
        raise ProviderError("failed", "Polymarket returned inconsistent order-book identity.")
    try:
        milliseconds = int(raw["timestamp"])
        timestamp = datetime.fromtimestamp(milliseconds / 1000, UTC)
        sides: dict[str, list[dict[str, str]]] = {}
        truncated = False
        for side in ("bids", "asks"):
            levels = raw[side]
            if not isinstance(levels, list):
                raise ValueError()
            levels = cast(list[Any], levels)
            truncated = truncated or len(levels) > limit
            parsed: list[tuple[Decimal, Decimal]] = []
            for level in levels:
                price, size = Decimal(str(level["price"])), Decimal(str(level["size"]))
                if not price.is_finite() or not size.is_finite() or not 0 <= price <= 1 or size < 0:
                    raise ValueError()
                parsed.append((price, size))
            # Polymarket lists the best bid and ask last; the best come first here.
            parsed.sort(key=lambda level: level[0], reverse=side == "bids")
            sides[side] = [{"price": str(p), "size": str(s)} for p, s in parsed[:limit]]
    except (KeyError, ValueError, TypeError, InvalidOperation, OverflowError):
        raise ProviderError(
            "failed", "Polymarket returned malformed order-book levels or time."
        ) from None
    return {
        **base,
        **sides,
        "snapshot_at": timestamp.isoformat(),
        "stale": now - timestamp.timestamp() > 300 or timestamp.timestamp() > now + 60,
        "levels_truncated": truncated,
        "availability": "available",
    }
