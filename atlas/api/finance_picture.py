"""Finance's money picture (`finance.picture`): each connected money app's catalogue reads, run at
once when the user opens Finance or refreshes it, and their answers made into four figures. Only
the user's ask runs it, never the engine's own work, and nothing of it is kept
(docs/adr/2026-11-18-the-round-never-reads-money-apps.md).

Each figure is an amount per currency, summed across the apps that answered and never across
currencies. An app whose read fails, or answers in a shape the picture can't read, leaves all of
its figures out and is named, so no figure stands on half an app's answer. With books connected
(QuickBooks, Xero), what is owed and overdue is theirs alone: a Stripe invoice synced into them
would otherwise count twice."""

from __future__ import annotations

import asyncio
import logging
import re
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime
from types import MappingProxyType
from typing import TYPE_CHECKING, Any, Literal, cast

import httpx

from atlas import config
from atlas.api.contracts.finance_picture import (
    FinancePicture,
    FinancePictureParams,
    PictureAmount,
    PictureFigure,
)
from atlas.api.contracts.registry_finance import FINANCE_PICTURE
from atlas.api.method_answers import answered_by
from atlas.connections.finance_accounts import finance_reaches
from atlas.connections.reach import Reach, Using
from atlas.integrations.errors import ProviderError
from atlas.store.connections import PROVIDER_NAMES

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection

logger = logging.getLogger(__name__)

type Json = dict[str, Any]
type Figure = Literal["cash", "owed_to_you", "overdue", "spent_this_month"]
# An amount as Atlas's money (`{amount_minor, currency, display}`), as the app's answer carries it.
type Money = object


@dataclass(frozen=True)
class Read:
    """One of an app's catalogue reads: its arguments at the user's `now`, the figures it gives,
    and each amount its answer puts in one of them. It isn't run while one of `ceded_to` is
    connected, whose answer holds the same money."""

    action: str
    gives: frozenset[Figure]
    arguments: Callable[[datetime], Json]
    amounts: Callable[[Json, datetime], Iterable[tuple[Figure, Money]]]
    ceded_to: frozenset[str] = frozenset()


def _stripe_balance(answer: Json, _now: datetime) -> Iterable[tuple[Figure, Money]]:
    for available in cast(list[Json], answer["available"]):
        yield "cash", available["amount"]


def _stripe_open(answer: Json, now: datetime) -> Iterable[tuple[Figure, Money]]:
    for invoice in cast(list[Json], answer["data"]):
        yield "owed_to_you", invoice["amount_remaining"]
        due = invoice.get("due_date")
        if due is not None and float(due) < now.timestamp():
            yield "overdue", invoice["amount_remaining"]


def _unpaid(
    key: str, owed: str, due: Callable[[Json], date | None]
) -> Callable[[Json, datetime], Iterable[tuple[Figure, Money]]]:
    """The books' unpaid invoices under `key`: each one's `owed`, overdue from the day after its
    due day."""

    def amounts(answer: Json, now: datetime) -> Iterable[tuple[Figure, Money]]:
        for invoice in cast(list[Json], answer.get(key) or []):
            yield "owed_to_you", invoice[owed]
            day = due(invoice)
            if day is not None and day < now.date():
                yield "overdue", invoice[owed]

    return amounts


def _quickbooks_due(invoice: Json) -> date | None:
    return date.fromisoformat(invoice["DueDate"]) if invoice.get("DueDate") else None


_XERO_DATE = re.compile(r"/Date\((-?\d+)")


def _xero_due(invoice: Json) -> date | None:
    """Xero's due day: its `DueDateString` ("2026-10-31T00:00:00"), else its `/Date(ms)/`."""
    if invoice.get("DueDateString"):
        return date.fromisoformat(str(invoice["DueDateString"])[:10])
    found = _XERO_DATE.match(str(invoice.get("DueDate") or ""))
    return datetime.fromtimestamp(int(found[1]) / 1000, UTC).date() if found else None


# The profit and loss report's sections that are money going out.
_SPENT = ("COGS", "Expenses", "OtherExpenses")


def _quickbooks_spent(answer: Json, _now: datetime) -> Iterable[tuple[Figure, Money]]:
    rows = cast(list[Json], cast(Json, answer.get("Rows") or {}).get("Row") or [])
    for row in rows:
        if row.get("group") in _SPENT:
            yield "spent_this_month", cast(list[Json], row["Summary"]["ColData"])[1]["value"]


def _month(now: datetime) -> Json:
    return {"start_date": now.date().replace(day=1).isoformat(), "end_date": now.date().isoformat()}


_OWED: frozenset[Figure] = frozenset({"owed_to_you", "overdue"})
_BOOKS = frozenset({"quickbooks", "xero"})

# Each money app the picture reads, by provider, with its reads in the order they run. Another
# app joins with its reads here.
READS: Mapping[str, tuple[Read, ...]] = MappingProxyType(
    {
        "stripe": (
            Read("balance_get", frozenset({"cash"}), lambda _: {}, _stripe_balance),
            Read(
                "invoices_list",
                _OWED,
                lambda _: {"status": "open", "limit": 100},
                _stripe_open,
                ceded_to=_BOOKS,
            ),
        ),
        "quickbooks": (
            Read(
                "invoices_list",
                _OWED,
                lambda _: {"unpaid_only": True},
                _unpaid("Invoice", "Balance", _quickbooks_due),
            ),
            Read(
                "report_profit_and_loss",
                frozenset({"spent_this_month"}),
                _month,
                _quickbooks_spent,
            ),
        ),
        "xero": (
            Read(
                "invoices_list",
                _OWED,
                lambda _: {"statuses": ["AUTHORISED"]},
                _unpaid("Invoices", "AmountDue", _xero_due),
            ),
        ),
    }
)


def _reads(provider: str, connected: frozenset[str]) -> tuple[Read, ...]:
    """The provider's reads the picture runs beside the `connected` providers."""
    return tuple(read for read in READS[provider] if not read.ceded_to & connected)


def _gives(provider: str, connected: frozenset[str]) -> frozenset[Figure]:
    return frozenset[Figure]().union(*(read.gives for read in _reads(provider, connected)))


def _amount(money: Money) -> tuple[str, int]:
    """An amount as (currency, minor units). Raises ValueError for one that isn't Atlas's money,
    such as an amount whose currency the app didn't say."""
    if isinstance(money, dict):
        currency, minor = cast(Json, money).get("currency"), cast(Json, money).get("amount_minor")
        if isinstance(currency, str) and currency and isinstance(minor, int):
            return currency, minor
    raise ValueError(f"not an amount: {money!r}")


type Found = dict[Figure, list[tuple[str, int]]]


async def _read(reach: Reach, reads: tuple[Read, ...], now: datetime) -> Found | None:
    """Every amount the account's `reads` give, by figure; None when any of them fails."""
    found: Found = {}
    name = PROVIDER_NAMES[reach.connection.provider]
    try:
        for read in reads:
            answer = await reach.finance().read(reach, read.action, read.arguments(now))
            for figure, money in read.amounts(answer, now):
                found.setdefault(figure, []).append(_amount(money))
    except (ProviderError, httpx.HTTPError) as error:
        logger.info("The money picture's read of %s failed: %s", name, error)
        return None
    except (KeyError, TypeError, ValueError, IndexError):
        logger.warning("The money picture couldn't read %s's answer", name, exc_info=True)
        return None
    return found


def _figure(
    figure: Figure, answered: list[tuple[Reach, Found]], connected: frozenset[str]
) -> PictureFigure:
    totals: dict[str, int] = {}
    givers: dict[str, dict[str, None]] = {}
    apps: dict[str, None] = {}
    for reach, found in answered:
        name = PROVIDER_NAMES[reach.connection.provider]
        if figure in _gives(reach.connection.provider, connected):
            apps[name] = None
        for currency, minor in found.get(figure, []):
            totals[currency] = totals.get(currency, 0) + minor
            givers.setdefault(currency, {})[name] = None
    return PictureFigure(
        amounts=[
            PictureAmount(currency=c, amount_minor=m, apps=list(givers[c]))
            for c, m in totals.items()
        ],
        apps=list(apps),
    )


async def read_picture(using: Using) -> FinancePicture:
    """The picture as the connected money apps say it now, in the user's time zone."""
    now = using.clock().astimezone(config.rep_timezone() or UTC)
    reaches = [r for r in finance_reaches(using) if r.connection.provider in READS]
    logger.info(
        "Reading the money picture from %s",
        ", ".join(PROVIDER_NAMES[r.connection.provider] for r in reaches) or "no money app",
    )
    connected = frozenset(r.connection.provider for r in reaches)
    results = await asyncio.gather(
        *(_read(reach, _reads(reach.connection.provider, connected), now) for reach in reaches)
    )
    answered = [(r, found) for r, found in zip(reaches, results, strict=True) if found is not None]
    failed = [r for r, found in zip(reaches, results, strict=True) if found is None]
    return FinancePicture(
        cash=_figure("cash", answered, connected),
        owed_to_you=_figure("owed_to_you", answered, connected),
        overdue=_figure("overdue", answered, connected),
        spent_this_month=_figure("spent_this_month", answered, connected),
        read_at=now.timestamp(),
        failed=list(dict.fromkeys(PROVIDER_NAMES[r.connection.provider] for r in failed)),
    )


async def picture(connection: RpcConnection, _params: FinancePictureParams) -> FinancePicture:
    accounts = connection.accounts
    return await read_picture(Using(connection.database, accounts.providers, accounts.clock))


FINANCE_PICTURE_ANSWERS = (answered_by(FINANCE_PICTURE, picture),)
