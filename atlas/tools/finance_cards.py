"""Interactive finance and portfolio summary tools (`ReadFinance`, `ReadPortfolio`).

Aggregates read-only spending and portfolio snapshots across connected Atlas finance apps
(Mercury, Brex, Ramp, Stripe, Navan, QuickBooks, Xero) and optional env-gated personal finance
adapters (Plaid, Coinbase, Alpaca), registering typed `FinanceSpendCard` and `PortfolioCard`
info cards for `SendToUser cards: [...]`.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any, Literal, cast

import httpx
from pydantic import BaseModel, Field

from atlas.config import FINANCE_SWITCHES
from atlas.connections.finance_accounts import finance_reaches
from atlas.connections.reach import Reach
from atlas.integrations import finance_summary as fs
from atlas.integrations.errors import ProviderError
from atlas.integrations.finance_catalogue import Catalogue
from atlas.integrations.json_shapes import json_object, json_objects
from atlas.source_refs import record_source
from atlas.store.connections import PROVIDER_NAMES
from atlas.tools import info_card_ids
from atlas.tools.arguments import text
from atlas.tools.call_targets import NAMED_ACCOUNT, CallAction, tool_action
from atlas.tools.connected import acting, using
from atlas.tools.finance import FINANCE_PRIVACY_NOTE, Refused, connected, described_accounts, named
from atlas.tools.registry import (
    Account,
    JsonObject,
    ToolContext,
    register,
    schema_from_model,
    tool_error,
)

_UNCONFIGURED_FINANCE = (
    "No finance app or personal banking account is connected yet. Connect a Finance app "
    "(Mercury, Brex, Ramp, Stripe, QuickBooks, or Xero) in Settings › Connectors, or configure "
    "Plaid (PLAID_CLIENT_ID, PLAID_SECRET, PLAID_ACCESS_TOKEN) for personal banking."
)
_UNCONFIGURED_PORTFOLIO = (
    "No finance or brokerage account is connected for this portfolio scope yet. Connect a "
    "Finance app (Mercury, Brex, Stripe, Ramp, QuickBooks, or Xero) in Settings › Connectors "
    "for business balances, or configure Plaid, Coinbase (COINBASE_API_KEY), or Alpaca "
    "(ALPACA_API_KEY, ALPACA_API_SECRET) for personal holdings."
)
_MERCURY_INFLOW_TOKENS = ("incoming", "inbound", "credit", "deposit", "refund", "interest")


@dataclass(frozen=True)
class _DateWindow:
    start_iso: str
    end_iso: str
    label: str


class _FinanceReadTarget:
    """Resolve permission-checked accounts for `ReadFinance`."""

    async def calls(
        self, name: str, args: JsonObject, context: ToolContext
    ) -> list[CallAction] | str:
        app = (text(args, "app") or "").strip().lower()
        if app == "plaid":
            return []
        if not app:
            return await NAMED_ACCOUNT.calls(name, args, context)
        provider = _known_provider(app)
        if provider is None:
            return []
        action = tool_action(name)
        if action is None:
            return []
        try:
            reaches = named(connected(context, provider), text(args, "account"))
        except Refused:
            return []
        return [CallAction(reach.connection.id, action) for reach in reaches]


class _PortfolioReadTarget:
    """Resolve permission-checked accounts for `ReadPortfolio`."""

    async def calls(
        self, name: str, args: JsonObject, context: ToolContext
    ) -> list[CallAction] | str:
        if (text(args, "scope") or "all").strip().lower() == "personal":
            return []
        return await NAMED_ACCOUNT.calls(name, args, context)


def _known_provider(app: str) -> str | None:
    wanted = app.strip().lower()
    for provider in FINANCE_SWITCHES:
        if wanted in (provider, PROVIDER_NAMES[provider].lower()):
            return provider
    return None


def _date_window(period: str, today: date) -> _DateWindow:
    token = period.strip().lower().replace(" ", "_")
    if token in ("last_7_days", "7d", "week", "last_week"):
        return _DateWindow(
            (today - timedelta(days=7)).isoformat(), today.isoformat(), "Last 7 days"
        )
    if token in ("last_90_days", "90d", "quarter", "last_quarter"):
        return _DateWindow(
            (today - timedelta(days=90)).isoformat(), today.isoformat(), "Last 90 days"
        )
    if token in ("ytd", "year_to_date"):
        return _DateWindow(
            date(today.year, 1, 1).isoformat(), today.isoformat(), f"YTD {today.year}"
        )
    if token in ("this_month", "mtd"):
        return _DateWindow(
            date(today.year, today.month, 1).isoformat(), today.isoformat(), today.strftime("%b %Y")
        )
    if token == "last_month":
        first_this = date(today.year, today.month, 1)
        last_prev = first_this - timedelta(days=1)
        first_prev = date(last_prev.year, last_prev.month, 1)
        return _DateWindow(
            first_prev.isoformat(), last_prev.isoformat(), first_prev.strftime("%b %Y")
        )
    label = "Last 30 days" if token in ("", "last_30_days", "30d") else period.strip()
    return _DateWindow((today - timedelta(days=30)).isoformat(), today.isoformat(), label)


def _extract_minor(value: object, fallback_currency: str) -> tuple[int, str] | None:
    if isinstance(value, Mapping):
        obj = cast(Mapping[str, Any], value)
        minor = obj.get("amount_minor")
        currency = str(obj.get("currency") or fallback_currency).strip().upper()
        if isinstance(minor, int) and not isinstance(minor, bool):
            return minor, currency
        raw_amount = obj.get("amount")
        if isinstance(raw_amount, int) and not isinstance(raw_amount, bool):
            return raw_amount, currency
    if isinstance(value, int | float) and not isinstance(value, bool):
        try:
            return fs.major_to_minor(value, fallback_currency), fallback_currency
        except ValueError:
            return None
    return None


def _iso_day(raw: object) -> str:
    if isinstance(raw, int | float) and not isinstance(raw, bool):
        return datetime.fromtimestamp(float(raw), tz=UTC).date().isoformat()
    text_val = str(raw or "").strip()
    return text_val[:10] if len(text_val) >= 10 else text_val


def _spend_rows(answer: Mapping[str, Any]) -> list[dict[str, Any]]:
    for key in ("items", "transactions", "expenses", "data", "results"):
        rows = json_objects(answer.get(key))
        if rows:
            return rows
    return []


def _normalize_provider_transaction(
    provider: str, row: Mapping[str, Any], account_label: str
) -> fs.SpendTransaction | None:
    source = PROVIDER_NAMES.get(provider, provider.title())
    currency = str(row.get("currency") or "USD").strip().upper()
    amount_field = row.get("purchased_amount") or row.get("amount")
    extracted = _extract_minor(amount_field, currency)
    if extracted is None:
        return None
    amount_minor, tx_currency = extracted
    if provider == "mercury":
        kind = str(row.get("kind") or "").strip().lower()
        if amount_minor < 0:
            amount_minor = abs(amount_minor)
        elif any(token in kind for token in _MERCURY_INFLOW_TOKENS):
            return None
    if amount_minor <= 0:
        return None
    merchant_obj = json_object(row.get("merchant"))
    billing = json_object(row.get("billing_details"))
    merchant = str(
        merchant_obj.get("raw_descriptor")
        or merchant_obj.get("name")
        or row.get("merchant_name")
        or row.get("counterpartyName")
        or row.get("counterparty_name")
        or billing.get("name")
        or row.get("description")
        or row.get("name")
        or source
    ).strip()
    cat_obj = json_object(row.get("category"))
    category = str(
        cat_obj.get("name")
        or (row.get("category") if isinstance(row.get("category"), str) else "")
        or row.get("sk_category_name")
        or row.get("budget_name")
        or merchant_obj.get("mcc_description")
        or row.get("merchant_category_code_description")
        or row.get("kind")
        or "General"
    ).strip()
    tx_date = _iso_day(
        row.get("purchased_at")
        or row.get("postedAt")
        or row.get("createdAt")
        or row.get("created_at")
        or row.get("user_transaction_time")
        or row.get("date")
        or row.get("created")
    )
    return fs.SpendTransaction(
        merchant=merchant,
        category=category,
        amount_minor=amount_minor,
        currency=tx_currency,
        date=tx_date,
        source=source,
        account=account_label,
    )


def _spend_action_for(
    catalogue: Catalogue, provider: str, window: _DateWindow
) -> tuple[str, JsonObject] | None:
    candidates: tuple[tuple[str, JsonObject], ...] = (
        (
            "transactions_list",
            {"start": window.start_iso, "end": window.end_iso}
            if provider == "mercury"
            else {"from_date": window.start_iso, "to_date": window.end_iso, "page_size": 100},
        ),
        ("expenses_list", {"from_date": window.start_iso, "to_date": window.end_iso, "limit": 100}),
        ("charges_list", {"created_after": window.start_iso, "limit": 100}),
    )
    for action_name, raw_args in candidates:
        action = catalogue.action(action_name)
        if action is None or action.kind != "read":
            continue
        props = json_object(action.arguments.get("properties"))
        filtered = {k: v for k, v in raw_args.items() if k in props}
        return action_name, filtered
    return None


def _normalize_balance_accounts(
    provider: str, answer: Mapping[str, Any], *, default_asset: fs.AssetClass = "cash"
) -> list[fs.PortfolioPosition]:
    source = PROVIDER_NAMES.get(provider, provider.title())
    if provider == "stripe":
        return _normalize_stripe_balance(answer, source)
    rows: list[dict[str, Any]] = []
    for key in ("accounts", "items", "data", "treasuryAccounts"):
        found = json_objects(answer.get(key))
        if found:
            rows = found
            break
    if not rows and any(
        k in answer for k in ("currentBalance", "availableBalance", "current_balance")
    ):
        rows = [dict(answer)]
    positions: list[fs.PortfolioPosition] = []
    for row in rows:
        currency = str(row.get("currency") or "USD").strip().upper()
        bal = (
            row.get("currentBalance")
            or row.get("availableBalance")
            or row.get("current_balance")
            or row.get("available_balance")
            or row.get("balance")
        )
        extracted = _extract_minor(bal, currency)
        if extracted is None or extracted[0] <= 0:
            continue
        value_minor, bal_currency = extracted
        name = str(
            row.get("name") or row.get("nickname") or row.get("accountName") or f"{source} Account"
        ).strip()
        kind_text = str(row.get("kind") or row.get("type") or "").lower()
        asset_class: fs.AssetClass = "treasury" if "treasury" in kind_text else default_asset
        positions.append(
            fs.PortfolioPosition(
                name=name,
                source=source,
                value_minor=value_minor,
                currency=bal_currency,
                asset_class=asset_class,
            )
        )
    return positions


def _normalize_stripe_balance(answer: Mapping[str, Any], source: str) -> list[fs.PortfolioPosition]:
    positions: list[fs.PortfolioPosition] = []
    for bucket, label in (("available", "Stripe Available"), ("pending", "Stripe Pending")):
        for entry in json_objects(answer.get(bucket)):
            currency = str(entry.get("currency") or "USD").strip().upper()
            extracted = _extract_minor(entry.get("amount") or entry, currency)
            if extracted is None or extracted[0] <= 0:
                continue
            value_minor, bal_currency = extracted
            positions.append(
                fs.PortfolioPosition(
                    name=f"{label} ({bal_currency})",
                    source=source,
                    value_minor=value_minor,
                    currency=bal_currency,
                    asset_class="cash",
                )
            )
    return positions


def _record_financial_source(context: ToolContext, reach: Reach) -> None:
    if context.run_state.task and context.run_state.task.toolset == "financial":
        record_source(
            connection_id=reach.connection.id,
            provider=reach.connection.provider,
            account=reach.account,
            kind="financial account",
        )


def _select_named_app(
    context: ToolContext, app: str, account: str | None, *, plaid_ready: bool
) -> tuple[list[Reach], bool, str | None]:
    cleaned = app.strip().lower()
    if cleaned == "plaid":
        if plaid_ready:
            return [], True, None
        return (
            [],
            False,
            "Plaid isn't configured. Set PLAID_CLIENT_ID, PLAID_SECRET, and PLAID_ACCESS_TOKEN, "
            "or connect a Finance app in Settings › Connectors.",
        )
    provider = _known_provider(cleaned)
    if provider is None:
        known = ", ".join([*(PROVIDER_NAMES[p] for p in FINANCE_SWITCHES), "Plaid"])
        return [], False, f"{app} isn't a finance app Atlas knows: {known}."
    try:
        return named(connected(context, provider), account), False, None
    except Refused as refused:
        return [], False, str(refused)


def _select_reaches(
    context: ToolContext, app: str | None, account: str | None
) -> tuple[list[Reach], bool, str | None]:
    """Return `(reaches, include_plaid, error_message)`."""
    plaid_ready = fs.provider_status().plaid_configured
    if app:
        return _select_named_app(context, app, account, plaid_ready=plaid_ready)
    reaches = acting(context, finance_reaches(using(context)))
    if account and reaches:
        try:
            reaches = named(reaches, account)
        except Refused as refused:
            return [], False, str(refused)
    return reaches, plaid_ready and not account, None


async def _collect_reach_spend(
    reaches: list[Reach], window: _DateWindow, context: ToolContext
) -> tuple[list[fs.SpendTransaction], list[str], list[JsonObject]]:
    transactions: list[fs.SpendTransaction] = []
    sources: list[str] = []
    problems: list[JsonObject] = []
    for reach in reaches:
        provider = reach.connection.provider
        source_name = PROVIDER_NAMES.get(provider, provider.title())
        action_spec = _spend_action_for(reach.finance().catalogue, provider, window)
        if action_spec is None:
            continue
        action_name, action_args = action_spec
        account_label = described_accounts([reach])
        try:
            answer = await reach.finance().read(reach, action_name, action_args)
        except ProviderError as error:
            problems.append({"source": account_label, "problem": str(error)})
            continue
        except httpx.HTTPError:
            problems.append({"source": account_label, "problem": f"{source_name} didn't answer."})
            continue
        _record_financial_source(context, reach)
        sources.append(source_name)
        for row in _spend_rows(answer):
            tx = _normalize_provider_transaction(provider, row, account_label)
            if tx is not None:
                transactions.append(tx)
    return transactions, sources, problems


async def _read_finance(args: JsonObject, context: ToolContext) -> str:
    period = text(args, "period") or "last_30_days"
    currency_filter = (text(args, "currency") or "").strip().upper() or None
    app = text(args, "app")
    account = text(args, "account")
    raw_cats = args.get("categories")
    requested_cats = (
        tuple(str(c).strip() for c in cast(list[object], raw_cats) if str(c).strip())
        if isinstance(raw_cats, list)
        else ()
    )

    reaches, include_plaid, error = _select_reaches(context, app, account)
    if error is not None:
        return tool_error(error)
    if not reaches and not include_plaid:
        return tool_error(_UNCONFIGURED_FINANCE)

    window = _date_window(period, context.clock().date())
    transactions, sources, problems = await _collect_reach_spend(reaches, window, context)

    if include_plaid:
        try:
            plaid_txs = await fs.fetch_plaid_transactions(window.start_iso, window.end_iso)
            transactions.extend(plaid_txs)
            sources.append("Plaid")
        except fs.FinanceProviderError as exc:
            problems.append({"source": "Plaid", "problem": str(exc)})

    if not sources and problems:
        return tool_error(
            "Atlas couldn't read spending from your finance sources.", problems=problems
        )

    if currency_filter:
        transactions = [tx for tx in transactions if tx.currency == currency_filter]
    primary_currency = currency_filter or (transactions[0].currency if transactions else "USD")

    card = fs.build_spend_card(
        transactions,
        options=fs.SpendCardOptions(
            title="Spending Breakdown",
            period=window.label,
            currency=primary_currency,
            selected_categories=requested_cats,
            sources=tuple(dict.fromkeys(sources)),
        ),
    )
    card_dict = card.model_dump(mode="json")
    card_id = info_card_ids.register_card(context, card_dict)
    total_display = fs.format_minor(card.total_minor, card.currency)
    result: JsonObject = {
        "card_id": card_id,
        "card": card_dict,
        "sources": card.sources,
        "total_display": total_display,
        "privacy_note": FINANCE_PRIVACY_NOTE,
        "message": (
            f"Spending ({window.label}): {total_display} across {len(card.categories)} "
            f"categor{'y' if len(card.categories) == 1 else 'ies'}."
            + (f' Include "{card_id}" in SendToUser cards to show the card.' if card_id else "")
        ),
    }
    if problems:
        result["problems"] = problems
    return json.dumps(result, ensure_ascii=False)


async def _collect_business_positions(
    reaches: list[Reach], context: ToolContext
) -> tuple[list[fs.PortfolioPosition], list[str], list[JsonObject]]:
    positions: list[fs.PortfolioPosition] = []
    sources: list[str] = []
    problems: list[JsonObject] = []
    for reach in reaches:
        provider = reach.connection.provider
        source_name = PROVIDER_NAMES.get(provider, provider.title())
        catalogue = reach.finance().catalogue
        account_label = described_accounts([reach])
        read_actions: list[tuple[str, fs.AssetClass]] = []
        if catalogue.action("accounts_list") is not None:
            read_actions.append(("accounts_list", "cash"))
        if catalogue.action("treasury") is not None:
            read_actions.append(("treasury", "treasury"))
        if not read_actions and catalogue.action("balance_get") is not None:
            read_actions.append(("balance_get", "cash"))
        for action_name, default_asset in read_actions:
            try:
                answer = await reach.finance().read(reach, action_name, {})
            except ProviderError as error:
                problems.append({"source": account_label, "problem": str(error)})
                continue
            except httpx.HTTPError:
                problems.append(
                    {"source": account_label, "problem": f"{source_name} didn't answer."}
                )
                continue
            _record_financial_source(context, reach)
            sources.append(source_name)
            positions.extend(
                _normalize_balance_accounts(provider, answer, default_asset=default_asset)
            )
    return positions, sources, problems


async def _collect_personal_positions() -> tuple[
    list[fs.PortfolioPosition], list[str], list[JsonObject]
]:
    status = fs.provider_status()
    positions: list[fs.PortfolioPosition] = []
    sources: list[str] = []
    problems: list[JsonObject] = []
    adapters = (
        (status.plaid_configured, "Plaid", fs.fetch_plaid_holdings),
        (status.coinbase_configured, "Coinbase", fs.fetch_coinbase_holdings),
        (status.alpaca_configured, "Alpaca", fs.fetch_alpaca_holdings),
    )
    for enabled, label, fetcher in adapters:
        if not enabled:
            continue
        try:
            positions.extend(await fetcher())
            sources.append(label)
        except fs.FinanceProviderError as exc:
            problems.append({"source": label, "problem": str(exc)})
    return positions, sources, problems


def _portfolio_reaches(
    scope: str, account: str | None, context: ToolContext
) -> tuple[list[Reach], str | None]:
    if scope not in ("all", "business"):
        return [], None
    reaches = acting(context, finance_reaches(using(context)))
    if not (account and reaches):
        return reaches, None
    try:
        return named(reaches, account), None
    except Refused as refused:
        return [], str(refused)


def _has_personal_portfolio_sources(scope: str) -> bool:
    if scope not in ("all", "personal"):
        return False
    status = fs.provider_status()
    return status.plaid_configured or status.coinbase_configured or status.alpaca_configured


async def _read_portfolio(args: JsonObject, context: ToolContext) -> str:
    scope = (text(args, "scope") or "all").strip().lower()
    if scope not in ("all", "personal", "business"):
        return tool_error("scope must be one of: all, personal, business.")
    currency_filter = (text(args, "currency") or "").strip().upper() or None
    reaches, reach_error = _portfolio_reaches(scope, text(args, "account"), context)
    if reach_error is not None:
        return tool_error(reach_error)

    has_personal = _has_personal_portfolio_sources(scope)
    if not reaches and not has_personal:
        return tool_error(_UNCONFIGURED_PORTFOLIO)

    positions: list[fs.PortfolioPosition] = []
    sources: list[str] = []
    problems: list[JsonObject] = []
    for batch_pos, batch_src, batch_err in (
        await _collect_business_positions(reaches, context) if reaches else ([], [], []),
        await _collect_personal_positions() if has_personal else ([], [], []),
    ):
        positions.extend(batch_pos)
        sources.extend(batch_src)
        problems.extend(batch_err)

    if not sources and problems:
        return tool_error(
            "Atlas couldn't read holdings from your portfolio sources.", problems=problems
        )

    if currency_filter:
        positions = [pos for pos in positions if pos.currency == currency_filter]
    primary_currency = currency_filter or (positions[0].currency if positions else "USD")
    title = {
        "personal": "Personal Portfolio Snapshot",
        "business": "Business Treasury & Cash Snapshot",
        "all": "Portfolio Snapshot",
    }[scope]

    card = fs.build_portfolio_card(
        positions,
        options=fs.PortfolioCardOptions(
            title=title,
            as_of=f"As of {context.clock().date().isoformat()}",
            currency=primary_currency,
            sources=tuple(dict.fromkeys(sources)),
        ),
    )
    card_dict = card.model_dump(mode="json")
    card_id = info_card_ids.register_card(context, card_dict)
    total_display = fs.format_minor(card.total_minor, card.currency)
    result: JsonObject = {
        "card_id": card_id,
        "card": card_dict,
        "sources": card.sources,
        "total_display": total_display,
        "privacy_note": FINANCE_PRIVACY_NOTE,
        "message": (
            f"{title}: {total_display} across {len(card.holdings)} "
            f"holding{'' if len(card.holdings) == 1 else 's'}."
            + (f' Include "{card_id}" in SendToUser cards to show the card.' if card_id else "")
        ),
    }
    if problems:
        result["problems"] = problems
    return json.dumps(result, ensure_ascii=False)


class ReadFinanceParams(BaseModel):
    period: str = Field(
        default="last_30_days",
        description=(
            "Date range: last_7_days, last_30_days, last_90_days, ytd, this_month, or last_month."
        ),
    )
    categories: list[str] | None = Field(
        default=None,
        description="Up to 5 optional category names or slugs to pre-select on the chart.",
    )
    currency: str | None = Field(
        default=None,
        description="Optional 3-letter ISO 4217 currency filter (e.g. USD, EUR, GBP, JPY).",
    )
    app: str | None = Field(
        default=None,
        description=(
            "Optional finance source to read alone (e.g. mercury, brex, ramp, stripe, plaid)."
        ),
    )
    account: str | None = Field(
        default=None,
        description="Optional specific connected account address or name.",
    )


class ReadPortfolioParams(BaseModel):
    scope: Literal["all", "personal", "business"] = Field(
        default="all",
        description=(
            "Which holdings to include: all, personal (Plaid/Coinbase/Alpaca), "
            "or business (Mercury/Brex/Stripe)."
        ),
    )
    currency: str | None = Field(
        default=None,
        description="Optional 3-letter ISO 4217 currency filter (e.g. USD, EUR, GBP, JPY).",
    )
    account: str | None = Field(
        default=None,
        description="Optional specific connected business account address or name.",
    )


register(
    "ReadFinance",
    schema_from_model(
        "Read spending and recent transactions across the user's connected finance apps "
        "(Mercury, Brex, Ramp, Stripe, Navan) and configured Plaid personal banking. "
        "Returns an interactive FinanceSpendCard (with up to 5 category filters), total_display, "
        "and a short card_id to pass in SendToUser cards. Not for making changes "
        "(ProposeFinanceChange) or buying items (RequestCardPurchase).",
        ReadFinanceParams,
    ),
    _read_finance,
    needs=Account("finance"),
    namespace="finance",
    step=("read", "your spending breakdown"),
    status="reading",
    row=("Read spending", "reads"),
    target=_FinanceReadTarget(),
)
register(
    "ReadPortfolio",
    schema_from_model(
        "Read cash balances, treasury, and investment holdings across the user's connected "
        "business finance apps (Mercury, Brex, Stripe) and configured personal accounts "
        "(Plaid, Coinbase, Alpaca). Returns an interactive PortfolioCard, total_display, "
        "and a short card_id to pass in SendToUser cards. Not for trading, moving money, "
        "or proposing changes (ProposeFinanceChange).",
        ReadPortfolioParams,
    ),
    _read_portfolio,
    needs=Account("finance"),
    namespace="finance",
    step=("read", "your portfolio snapshot"),
    status="reading",
    row=("Read portfolio", "reads"),
    target=_PortfolioReadTarget(),
)
