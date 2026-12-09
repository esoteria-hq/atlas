"""Finance's money picture (`finance.picture`): each connected money app's catalogue reads, run at
once when the user opens Finance or refreshes it, and their answers made into four figures. Only
the user's ask runs it, never the engine's own work, and nothing of it is kept
(docs/adr/2026-11-18-the-round-never-reads-money-apps.md).

Each figure is an amount per currency, summed across the apps that answered and never across
currencies. An app whose read fails, or answers in a shape the picture can't read, leaves all of
its figures out and is named, so no figure stands on half an app's answer. Unpaid invoices are
read page after page, up to `_MOST_PAGES` an app; past it the answer names the app in `cut`. With
books connected (QuickBooks, Xero), what is owed and overdue is theirs alone: a Stripe invoice
synced into them would otherwise count twice."""

from __future__ import annotations

import asyncio
import logging
import re
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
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
from atlas.api.method_answers import rpc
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
    and each amount its answer puts in one of them. A paged read's `following` gives the next
    page's arguments from this page's and its answer, None after the last. It isn't run while one
    of `ceded_to` is connected, whose answer holds the same money."""

    action: str
    gives: frozenset[Figure]
    arguments: Callable[[datetime], Json]
    amounts: Callable[[Json, datetime], Iterable[tuple[Figure, Money]]]
    following: Callable[[Json, Json], Json | None] = lambda _arguments, _answer: None
    ceded_to: frozenset[str] = frozenset()


# The most pages of one read the picture takes from an app: 1,000 unpaid invoices at 100 a page.
_MOST_PAGES = 10
# The rows a full page of QuickBooks' query or of Xero's invoices holds.
_PAGE = 100


def _stripe_balance(answer: Json, _now: datetime) -> Iterable[tuple[Figure, Money]]:
    for available in cast(list[Json], answer["available"]):
        yield "cash", available["amount"]


def _bank_balances(
    key: str, available: str, more: str | None = None
) -> Callable[[Json, datetime], Iterable[tuple[Figure, Money]]]:
    """A bank's accounts under `key`: each one's `available` balance is cash. An answer whose
    `more` says another page follows is half the bank's cash, since its accounts read takes no
    page to ask for, so it is read as one the picture can't read."""

    def amounts(answer: Json, _now: datetime) -> Iterable[tuple[Figure, Money]]:
        if more is not None and answer.get(more):
            raise ValueError(f"the accounts go on past this page: {more}")
        for account in cast(list[Json], answer[key]):
            yield "cash", account[available]

    return amounts


def _stripe_after(arguments: Json, answer: Json) -> Json | None:
    invoices = cast(list[Json], answer["data"])
    if not answer.get("has_more") or not invoices:
        return None
    return {**arguments, "starting_after": invoices[-1]["id"]}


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


def _quickbooks_after(arguments: Json, answer: Json) -> Json | None:
    rows = len(cast(list[Json], answer.get("Invoice") or []))
    if rows < _PAGE:
        return None
    return {**arguments, "start_position": int(arguments.get("start_position") or 1) + rows}


def _xero_after(arguments: Json, answer: Json) -> Json | None:
    if len(cast(list[Json], answer.get("Invoices") or [])) < _PAGE:
        return None
    return {**arguments, "page": int(arguments.get("page") or 1) + 1}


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
                following=_stripe_after,
                ceded_to=_BOOKS,
            ),
        ),
        "quickbooks": (
            Read(
                "invoices_list",
                _OWED,
                lambda _: {"unpaid_only": True},
                _unpaid("Invoice", "Balance", _quickbooks_due),
                following=_quickbooks_after,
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
                following=_xero_after,
            ),
        ),
        "mercury": (
            Read(
                "accounts_list",
                frozenset({"cash"}),
                lambda _: {},
                _bank_balances("accounts", "availableBalance"),
            ),
        ),
        "brex": (
            Read(
                "accounts_list",
                frozenset({"cash"}),
                lambda _: {},
                _bank_balances("items", "available_balance", more="next_cursor"),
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


@dataclass
class Found:
    """What an account's reads gave: every amount, by figure, and whether a paged read had more
    pages than `_MOST_PAGES`."""

    amounts: dict[Figure, list[tuple[str, int]]] = field(
        default_factory=dict[Figure, list[tuple[str, int]]]
    )
    cut: bool = False


async def _read(reach: Reach, reads: tuple[Read, ...], now: datetime) -> Found | None:
    """Every amount the account's `reads` give, by figure; None when any of them fails."""
    found = Found()
    name = PROVIDER_NAMES[reach.connection.provider]
    try:
        for read in reads:
            arguments: Json | None = read.arguments(now)
            for _ in range(_MOST_PAGES):
                if arguments is None:
                    break
                answer = await reach.finance().read(reach, read.action, arguments)
                for figure, money in read.amounts(answer, now):
                    found.amounts.setdefault(figure, []).append(_amount(money))
                arguments = read.following(arguments, answer)
            found.cut = found.cut or arguments is not None
    except (ProviderError, httpx.HTTPError) as error:
        logger.info("The money picture's read of %s failed: %s", name, error)
        return None
    except (KeyError, TypeError, ValueError, IndexError):
        logger.warning("The money picture couldn't read %s's answer", name, exc_info=True)
        return None
    except Exception:
        # One app's broken read never blanks the others' figures.
        logger.exception("The money picture's read of %s broke", name)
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
        for currency, minor in found.amounts.get(figure, []):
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
        cut=list(
            dict.fromkeys(
                PROVIDER_NAMES[r.connection.provider] for r, found in answered if found.cut
            )
        ),
    )


async def picture(connection: RpcConnection, _params: FinancePictureParams) -> FinancePicture:
    accounts = connection.accounts
    return await read_picture(Using(connection.database, accounts.providers, accounts.clock))


FINANCE_PICTURE_ANSWERS = (
    rpc(
        "finance.picture",
        picture,
        (
            "Cash, what is owed to the user, what of it is overdue and what was spent this"
            " month, read now from each connected money app's reads (Stripe, QuickBooks, Xero)."
            " Each figure is one amount per currency, never added across currencies, with the"
            " apps it was read from. An app that doesn't answer leaves its figures out and is"
            " named under failed. Nothing is kept: Finance asks when it opens and when the user"
            " refreshes, never on a timer."
        ),
    ),
)
