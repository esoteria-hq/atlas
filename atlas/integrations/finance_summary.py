"""Pure finance summary builders, exact minor-unit formatting, and optional env-gated adapters.

Leaf integration module: imports only base card shapes (`atlas.info_card_shapes`) and integration
primitives (`bounded_http`, `errors`, `json_shapes`). Optional personal banking and brokerage
adapters (`PLAID_*`, `COINBASE_API_KEY`, `ALPACA_API_KEY` + `ALPACA_API_SECRET`) never crash when
unconfigured and never include secrets in errors.
"""

from __future__ import annotations

import asyncio
import os
import re
from collections.abc import AsyncGenerator, Mapping, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any, Literal, cast

import httpx

from atlas.authority import check_research
from atlas.info_card_shapes import (
    FinanceSpendCard,
    FinanceSpendCategory,
    FinanceTransactionItem,
    PortfolioCard,
    PortfolioHolding,
)
from atlas.integrations.bounded_http import response as bounded_response
from atlas.integrations.errors import ProviderError
from atlas.integrations.json_shapes import json_object, json_objects

MAX_SELECTED_CATEGORIES = 5
_PALETTE_SIZE = 8
_TIMEOUT = httpx.Timeout(30.0, connect=10.0)
_SECONDS = 30

_DECIMALS: dict[str, int] = {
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
_CURRENCY_SYMBOLS: dict[str, str] = {
    "USD": "$",
    "EUR": "€",
    "GBP": "£",
    "JPY": "¥",
    "KRW": "₩",
}
_FIAT_CODES = frozenset({"USD", "EUR", "GBP", "CAD", "AUD", "CHF", "JPY", "KRW", "SGD", "HKD"})
_PLAID_URLS: dict[str, str] = {
    "sandbox": "https://sandbox.plaid.com",
    "development": "https://development.plaid.com",
    "production": "https://production.plaid.com",
}
_COINBASE_ACCOUNTS_URL = "https://api.coinbase.com/v2/accounts"
_SLUG_RE = re.compile(r"[^a-z0-9]+")

type AssetClass = Literal["cash", "equity", "etf", "crypto", "treasury", "other"]

_custom_transport: httpx.AsyncBaseTransport | None = None
_shared_client: tuple[asyncio.AbstractEventLoop, httpx.AsyncClient] | None = None


@dataclass(frozen=True)
class FinanceProviderStatus:
    """Which optional env-gated personal finance and brokerage providers are configured."""

    plaid_configured: bool
    coinbase_configured: bool
    alpaca_configured: bool


@dataclass(frozen=True)
class SpendTransaction:
    """One normalized outflow transaction for spend aggregation."""

    merchant: str
    category: str
    amount_minor: int
    currency: str = "USD"
    date: str = ""
    source: str = ""
    account: str | None = None


@dataclass(frozen=True)
class SpendCardOptions:
    """Display and filter options for `build_spend_card`."""

    title: str = "Spending Breakdown"
    period: str = "Last 30 days"
    currency: str = "USD"
    selected_categories: tuple[str, ...] = ()
    sources: tuple[str, ...] = ()
    url: str | None = None
    max_transactions: int = 50


@dataclass(frozen=True)
class PortfolioPosition:
    """One normalized holding or cash balance for portfolio aggregation."""

    name: str
    source: str
    value_minor: int
    currency: str = "USD"
    asset_class: AssetClass = "other"
    symbol: str | None = None
    change_pct: float | None = None


@dataclass(frozen=True)
class PortfolioCardOptions:
    """Display options for `build_portfolio_card`."""

    title: str = "Portfolio Snapshot"
    as_of: str = "Updated today"
    currency: str = "USD"
    change_label: str | None = None
    sources: tuple[str, ...] = ()
    url: str | None = None


class FinanceProviderError(Exception):
    """Key-safe failure from an optional personal finance or brokerage provider."""

    def __init__(
        self,
        message: str,
        *,
        configured: bool = True,
        retryable: bool = False,
        status: int | None = None,
    ) -> None:
        super().__init__(message)
        self.configured = configured
        self.retryable = retryable
        self.status = status


def transport() -> httpx.AsyncBaseTransport | None:
    """Return the active custom httpx transport, or None to use the real network."""
    return _custom_transport


def set_transport(custom: httpx.AsyncBaseTransport | None) -> None:
    """Swap the httpx transport used by finance adapters (pass None to restore default)."""
    global _custom_transport
    _custom_transport = custom


def _currency_decimals(currency: str) -> int:
    """Number of decimal places for an ISO 4217 currency code."""
    return _DECIMALS.get(currency.strip().upper(), 2)


def format_minor(amount_minor: int, currency: str) -> str:
    """Format an integer minor-unit amount cleanly without float drift."""
    code = (currency or "USD").strip().upper()
    decimals = _currency_decimals(code)
    abs_minor = abs(amount_minor)
    if decimals == 0:
        formatted = f"{abs_minor:,}"
    else:
        whole, frac = divmod(abs_minor, 10**decimals)
        formatted = f"{whole:,}.{frac:0{decimals}d}"
    sign = "-" if amount_minor < 0 else ""
    symbol = _CURRENCY_SYMBOLS.get(code)
    return f"{sign}{symbol}{formatted}" if symbol else f"{sign}{formatted} {code}"


def major_to_minor(value: str | int | float | Decimal, currency: str) -> int:
    """Convert a major-unit amount to exact integer minor units via Decimal."""
    decimals = _currency_decimals(currency)
    try:
        dec = Decimal(str(value).strip())
    except (InvalidOperation, ValueError) as exc:
        raise ValueError(f"Invalid monetary amount: {value!r}") from exc
    if not dec.is_finite():
        raise ValueError(f"Non-finite monetary amount: {value!r}")
    return int(dec.scaleb(decimals).to_integral_value())


def _category_slug(name: str) -> str:
    """Stable lowercase category slug for filter ids."""
    cleaned = _SLUG_RE.sub("-", name.strip().lower()).strip("-")
    return cleaned or "uncategorized"


def _human_category(raw: str) -> str:
    text = raw.strip()
    if not text:
        return "Uncategorized"
    if "_" in text and text.upper() == text:
        words = [part.capitalize() for part in text.split("_") if part]
        return " ".join(words).replace(" And ", " & ")
    return text


def _pick_selected_categories(
    categories: Sequence[FinanceSpendCategory], requested: Sequence[str]
) -> list[str]:
    if not categories:
        return []
    if not requested:
        return [cat.id for cat in categories[:MAX_SELECTED_CATEGORIES]]
    by_slug = {cat.id: cat.id for cat in categories}
    by_name = {cat.name.lower(): cat.id for cat in categories}
    chosen: list[str] = []
    for item in requested:
        token = item.strip()
        if not token:
            continue
        matched = by_slug.get(_category_slug(token)) or by_name.get(token.lower())
        if matched and matched not in chosen:
            chosen.append(matched)
        if len(chosen) >= MAX_SELECTED_CATEGORIES:
            break
    return chosen or [cat.id for cat in categories[:MAX_SELECTED_CATEGORIES]]


def build_spend_card(
    transactions: Sequence[SpendTransaction],
    *,
    options: SpendCardOptions | None = None,
) -> FinanceSpendCard:
    """Aggregate normalized outflows into a typed `FinanceSpendCard` capped at 5 default filters."""
    opts = options or SpendCardOptions()
    currency = opts.currency.strip().upper() or "USD"
    positive = [tx for tx in transactions if tx.amount_minor > 0]
    totals: dict[str, int] = {}
    counts: dict[str, int] = {}
    names: dict[str, str] = {}
    items: list[FinanceTransactionItem] = []

    for tx in positive:
        display_cat = _human_category(tx.category)
        slug = _category_slug(display_cat)
        names.setdefault(slug, display_cat)
        totals[slug] = totals.get(slug, 0) + tx.amount_minor
        counts[slug] = counts.get(slug, 0) + 1
        items.append(
            FinanceTransactionItem(
                merchant=tx.merchant.strip() or "Merchant",
                category_id=slug,
                amount_minor=tx.amount_minor,
                currency=(tx.currency or currency).strip().upper(),
                date=tx.date.strip() or opts.period,
                account=tx.account,
            )
        )

    ordered_slugs = sorted(totals, key=lambda slug: (-totals[slug], -counts[slug], slug))
    categories = [
        FinanceSpendCategory(
            id=slug,
            name=names[slug],
            amount_minor=totals[slug],
            transaction_count=counts[slug],
            color_index=idx % _PALETTE_SIZE,
        )
        for idx, slug in enumerate(ordered_slugs)
    ]
    items.sort(key=lambda item: item.date, reverse=True)
    sources = list(dict.fromkeys([*opts.sources, *(tx.source for tx in positive if tx.source)]))
    return FinanceSpendCard(
        title=opts.title,
        period=opts.period,
        currency=currency,
        total_minor=sum(cat.amount_minor for cat in categories),
        sources=sources,
        categories=categories,
        transactions=items[: max(0, opts.max_transactions)],
        default_selected_categories=_pick_selected_categories(categories, opts.selected_categories),
        url=opts.url,
    )


def _allocations(values: Sequence[int], total_minor: int) -> list[float]:
    if not values or total_minor <= 0:
        return [0.0 for _ in values]
    raw = [round(max(0.0, min(100.0, (val * 100.0) / total_minor)), 2) for val in values]
    drift = round(100.0 - sum(raw), 2)
    if drift != 0.0 and raw:
        raw[0] = round(max(0.0, min(100.0, raw[0] + drift)), 2)
    return raw


def _headline_change_label(positions: Sequence[PortfolioPosition]) -> str | None:
    weighted = [
        (pos.value_minor, pos.change_pct) for pos in positions if pos.change_pct is not None
    ]
    weight_sum = sum(val for val, _ in weighted if val > 0)
    if weight_sum <= 0:
        return None
    pct = sum(val * chg for val, chg in weighted if val > 0) / weight_sum
    sign = "+" if pct >= 0 else ""
    return f"{sign}{pct:.1f}%"


def build_portfolio_card(
    positions: Sequence[PortfolioPosition],
    *,
    options: PortfolioCardOptions | None = None,
) -> PortfolioCard:
    """Aggregate normalized holdings into a typed `PortfolioCard` with exact totals and shares."""
    opts = options or PortfolioCardOptions()
    currency = opts.currency.strip().upper() or "USD"
    kept = sorted(
        (pos for pos in positions if pos.value_minor >= 0),
        key=lambda pos: (-pos.value_minor, pos.name.lower()),
    )
    total_minor = sum(pos.value_minor for pos in kept)
    allocs = _allocations([pos.value_minor for pos in kept], total_minor)
    holdings = [
        PortfolioHolding(
            name=pos.name.strip() or "Holding",
            symbol=pos.symbol.strip().upper() if pos.symbol else None,
            source=pos.source.strip() or "Account",
            asset_class=pos.asset_class,
            value_minor=pos.value_minor,
            allocation_pct=alloc,
            change_pct=round(pos.change_pct, 2) if pos.change_pct is not None else None,
        )
        for pos, alloc in zip(kept, allocs, strict=True)
    ]
    sources = list(dict.fromkeys([*opts.sources, *(pos.source for pos in kept if pos.source)]))
    change_label = opts.change_label or _headline_change_label(kept)
    return PortfolioCard(
        title=opts.title,
        as_of=opts.as_of,
        currency=currency,
        total_minor=total_minor,
        change_label=change_label,
        sources=sources,
        holdings=holdings,
        url=opts.url,
    )


def provider_status() -> FinanceProviderStatus:
    """Report which optional env-gated personal finance / brokerage providers are configured."""
    plaid = all(
        os.environ.get(name, "").strip()
        for name in ("PLAID_ACCESS_TOKEN", "PLAID_CLIENT_ID", "PLAID_SECRET")
    )
    coinbase = bool(os.environ.get("COINBASE_API_KEY", "").strip())
    alpaca = all(
        os.environ.get(name, "").strip() for name in ("ALPACA_API_KEY", "ALPACA_API_SECRET")
    )
    return FinanceProviderStatus(
        plaid_configured=plaid,
        coinbase_configured=coinbase,
        alpaca_configured=alpaca,
    )


@asynccontextmanager
async def _http_client() -> AsyncGenerator[httpx.AsyncClient]:
    global _shared_client
    custom = transport()
    if custom is not None:
        async with httpx.AsyncClient(timeout=_TIMEOUT, transport=custom) as client:
            yield client
        return
    loop = asyncio.get_running_loop()
    if _shared_client is None or _shared_client[0] is not loop or _shared_client[1].is_closed:
        _shared_client = (loop, httpx.AsyncClient(timeout=_TIMEOUT))
    yield _shared_client[1]


def _refusal(provider_name: str, status: int) -> str:
    if status in (401, 403):
        return f"{provider_name} refused the configured credentials (HTTP {status})."
    if status == 429:
        return f"{provider_name} rate-limited the request. Try again in a moment."
    if status in (400, 422):
        return f"{provider_name} rejected the request parameters (HTTP {status})."
    return f"{provider_name} returned an error (HTTP {status})."


async def _request_json(
    provider_name: str,
    method: str,
    url: str,
    *,
    headers: dict[str, str] | None = None,
    payload: dict[str, Any] | None = None,
) -> Any:
    async with _http_client() as http:
        try:
            check_research()
            async with asyncio.timeout(_SECONDS):
                request = http.build_request(method, url, headers=headers or {}, json=payload)
                response = await bounded_response(http, request)
        except (httpx.TimeoutException, TimeoutError):
            raise FinanceProviderError(
                f"{provider_name} did not answer in time. Try again in a moment.", retryable=True
            ) from None
        except ProviderError as error:
            raise FinanceProviderError(str(error)) from None
        except httpx.HTTPError:
            raise FinanceProviderError(
                f"Atlas could not reach {provider_name}. Try again in a moment.", retryable=True
            ) from None
    status = response.status_code
    if status not in (200, 201):
        raise FinanceProviderError(
            _refusal(provider_name, status),
            retryable=status == 429 or status >= 500,
            status=status,
        )
    try:
        return response.json()
    except ValueError:
        raise FinanceProviderError(f"Atlas could not read {provider_name}'s answer.") from None


def _plaid_credentials() -> tuple[str, str, str, str]:
    client_id = os.environ.get("PLAID_CLIENT_ID", "").strip()
    secret = os.environ.get("PLAID_SECRET", "").strip()
    token = os.environ.get("PLAID_ACCESS_TOKEN", "").strip()
    if not (client_id and secret and token):
        raise FinanceProviderError(
            "Plaid is not configured: set PLAID_CLIENT_ID, PLAID_SECRET, and PLAID_ACCESS_TOKEN.",
            configured=False,
        )
    env = os.environ.get("PLAID_ENV", "production").strip().lower()
    base_url = _PLAID_URLS.get(env, _PLAID_URLS["production"])
    return base_url, client_id, secret, token


def _plaid_category(raw: Mapping[str, Any]) -> str:
    pfc = json_object(raw.get("personal_finance_category"))
    primary = pfc.get("primary")
    if isinstance(primary, str) and primary.strip():
        return _human_category(primary)
    categories = raw.get("category")
    if isinstance(categories, list) and categories:
        first = cast(list[object], categories)[0]
        if isinstance(first, str) and first.strip():
            return first.strip()
    return "General"


async def fetch_plaid_transactions(start_date: str, end_date: str) -> list[SpendTransaction]:
    """Fetch Plaid transactions for `[start_date, end_date]` (YYYY-MM-DD)."""
    base_url, client_id, secret, token = _plaid_credentials()
    answer = await _request_json(
        "Plaid",
        "POST",
        f"{base_url}/transactions/get",
        payload={
            "client_id": client_id,
            "secret": secret,
            "access_token": token,
            "start_date": start_date,
            "end_date": end_date,
        },
    )
    data = json_object(answer)
    account_names = {
        str(acc.get("account_id") or ""): str(acc.get("name") or acc.get("official_name") or "")
        for acc in json_objects(data.get("accounts"))
    }
    transactions: list[SpendTransaction] = []
    for raw in json_objects(data.get("transactions")):
        amount = raw.get("amount")
        if not isinstance(amount, int | float) or isinstance(amount, bool) or amount <= 0:
            continue
        currency = str(raw.get("iso_currency_code") or "USD").strip().upper()
        try:
            minor = major_to_minor(amount, currency)
        except ValueError:
            continue
        merchant = str(raw.get("merchant_name") or raw.get("name") or "Merchant").strip()
        account_id = str(raw.get("account_id") or "")
        transactions.append(
            SpendTransaction(
                merchant=merchant,
                category=_plaid_category(raw),
                amount_minor=minor,
                currency=currency,
                date=str(raw.get("date") or ""),
                source="Plaid",
                account=account_names.get(account_id) or None,
            )
        )
    return transactions


def _plaid_asset_class(kind: str, subtype: str) -> AssetClass:
    lowered = f"{kind} {subtype}".lower()
    if "etf" in lowered:
        return "etf"
    if "crypto" in lowered:
        return "crypto"
    if "treasury" in lowered or "bond" in lowered or "fixed income" in lowered:
        return "treasury"
    if "equity" in lowered or "stock" in lowered or "investment" in lowered:
        return "equity"
    if (
        "depository" in lowered
        or "checking" in lowered
        or "savings" in lowered
        or "cash" in lowered
    ):
        return "cash"
    return "other"


async def fetch_plaid_holdings() -> list[PortfolioPosition]:
    """Fetch Plaid account cash balances and investment holdings."""
    base_url, client_id, secret, token = _plaid_credentials()
    creds = {"client_id": client_id, "secret": secret, "access_token": token}
    answer = await _request_json("Plaid", "POST", f"{base_url}/accounts/balance/get", payload=creds)
    positions: list[PortfolioPosition] = []
    for acc in json_objects(json_object(answer).get("accounts")):
        balances = json_object(acc.get("balances"))
        current = balances.get("current")
        if not isinstance(current, int | float) or isinstance(current, bool) or current <= 0:
            continue
        currency = str(balances.get("iso_currency_code") or "USD").strip().upper()
        try:
            minor = major_to_minor(current, currency)
        except ValueError:
            continue
        name = str(acc.get("name") or acc.get("official_name") or "Plaid Account").strip()
        asset_class = _plaid_asset_class(str(acc.get("type") or ""), str(acc.get("subtype") or ""))
        positions.append(
            PortfolioPosition(
                name=name,
                source="Plaid",
                value_minor=minor,
                currency=currency,
                asset_class=asset_class,
            )
        )
    return positions


async def fetch_coinbase_holdings() -> list[PortfolioPosition]:
    """Fetch positive balances from Coinbase v2 accounts API."""
    api_key = os.environ.get("COINBASE_API_KEY", "").strip()
    if not api_key:
        raise FinanceProviderError(
            "Coinbase is not configured: set COINBASE_API_KEY.", configured=False
        )
    answer = await _request_json(
        "Coinbase",
        "GET",
        _COINBASE_ACCOUNTS_URL,
        headers={"Authorization": f"Bearer {api_key}", "Accept": "application/json"},
    )
    positions: list[PortfolioPosition] = []
    for raw in json_objects(json_object(answer).get("data")):
        native = json_object(raw.get("native_balance")) or json_object(raw.get("balance"))
        amount_raw = native.get("amount")
        if amount_raw is None:
            continue
        currency = str(native.get("currency") or "USD").strip().upper()
        try:
            minor = major_to_minor(str(amount_raw), currency)
        except ValueError:
            continue
        if minor <= 0:
            continue
        asset_obj = json_object(raw.get("currency"))
        symbol = str(asset_obj.get("code") or raw.get("currency") or "").strip().upper() or None
        asset_class: AssetClass = "cash" if symbol in _FIAT_CODES else "crypto"
        name = str(raw.get("name") or symbol or "Coinbase Asset").strip()
        positions.append(
            PortfolioPosition(
                name=name,
                source="Coinbase",
                value_minor=minor,
                currency=currency,
                asset_class=asset_class,
                symbol=symbol,
            )
        )
    return positions


def _alpaca_asset_class(raw_class: str, symbol: str) -> AssetClass:
    lowered = raw_class.lower()
    if "crypto" in lowered:
        return "crypto"
    if symbol in {"VOO", "SPY", "QQQ", "VTI", "IVV", "VXUS", "BND", "SGOV"}:
        return "etf"
    if "equity" in lowered:
        return "equity"
    return "other"


def _alpaca_cash_position(account: Mapping[str, Any], currency: str) -> PortfolioPosition | None:
    cash_raw = account.get("cash")
    if cash_raw is None:
        return None
    try:
        cash_minor = major_to_minor(str(cash_raw), currency)
    except ValueError:
        return None
    if cash_minor <= 0:
        return None
    return PortfolioPosition(
        name="Alpaca Cash",
        source="Alpaca",
        value_minor=cash_minor,
        currency=currency,
        asset_class="cash",
    )


def _alpaca_row_position(row: Mapping[str, Any], currency: str) -> PortfolioPosition | None:
    market_val = row.get("market_value")
    if market_val is None:
        return None
    try:
        minor = major_to_minor(str(market_val), currency)
    except ValueError:
        return None
    if minor <= 0:
        return None
    symbol = str(row.get("symbol") or "").strip().upper()
    plpc = row.get("unrealized_plpc")
    change_pct: float | None = None
    if plpc is not None:
        try:
            change_pct = float(plpc) * 100.0
        except (TypeError, ValueError):
            change_pct = None
    return PortfolioPosition(
        name=symbol or "Alpaca Position",
        source="Alpaca",
        value_minor=minor,
        currency=currency,
        asset_class=_alpaca_asset_class(str(row.get("asset_class") or ""), symbol),
        symbol=symbol or None,
        change_pct=change_pct,
    )


async def fetch_alpaca_holdings() -> list[PortfolioPosition]:
    """Fetch Alpaca cash balance and brokerage positions."""
    key = os.environ.get("ALPACA_API_KEY", "").strip()
    secret = os.environ.get("ALPACA_API_SECRET", "").strip()
    if not (key and secret):
        raise FinanceProviderError(
            "Alpaca is not configured: set ALPACA_API_KEY and ALPACA_API_SECRET.", configured=False
        )
    paper = os.environ.get("ALPACA_PAPER", "").strip().lower() in {"1", "true", "yes"}
    default_base = "https://paper-api.alpaca.markets" if paper else "https://api.alpaca.markets"
    base_url = os.environ.get("ALPACA_BASE_URL", default_base).strip().rstrip("/")
    headers = {"APCA-API-KEY-ID": key, "APCA-API-SECRET-KEY": secret, "Accept": "application/json"}

    account_raw = json_object(
        await _request_json("Alpaca", "GET", f"{base_url}/v2/account", headers=headers)
    )
    positions_raw = json_objects(
        await _request_json("Alpaca", "GET", f"{base_url}/v2/positions", headers=headers)
    )
    currency = str(account_raw.get("currency") or "USD").strip().upper()
    positions: list[PortfolioPosition] = []
    if (cash := _alpaca_cash_position(account_raw, currency)) is not None:
        positions.append(cash)
    positions.extend(
        pos for row in positions_raw if (pos := _alpaca_row_position(row, currency)) is not None
    )
    return positions
