"""Atlas mailboxes on a Sales quote (`.scratch/stackless/spec.md`, Atlas mailboxes): its Atlas
mailboxes and Mailbox domains lines, priced by the supplier's free price check of the exact order,
never guessed and never by the model. Offered only while the price list prices a mailbox month
and a domain year and the Profile's Atlas-supplied Instantly workspace is connected
(`available`).

The rep's plan says how many mailboxes and for how many months. Atlas takes pre-warmed domains
for sale, in the supplier's order, of the products priced a mailbox a month, until their
mailboxes (which come with each domain, made already) come to that many, and checks the price of
exactly that order (`offer`); when the check fails Atlas says it can't quote mailboxes now. Each
line's price each is the supplier's plus the price list's markup (none while Stackless is
tested): a mailbox for each month paid, a domain for each year those months reach into
(`periods`). The quote keeps the check (`mailboxes.check`: when, the domains, the mailboxes and
the prices it gave). The card's months buttons and the rep's words change the months and the total
with them (`with_months`), the check standing; another number of mailboxes, or a quote gone
stale, is checked afresh (`for_revision`)."""

import math
from collections.abc import Mapping
from datetime import UTC, date, datetime
from typing import Any, cast

import httpx

from atlas import config
from atlas.approvals.sales_quotes import QuoteRefused, stale
from atlas.connections.reach import Reach, Using, atlas_supplied
from atlas.integrations import instantly_orders
from atlas.integrations.errors import ProviderError
from atlas.integrations.instantly_orders import DOMAIN_YEAR, MAILBOX_MONTH, Order
from atlas.store import atlas_balance
from atlas.store.approvals import JsonObject

UNAVAILABLE = (
    "Atlas mailboxes aren't switched on for this user, so there are none to quote: send from one"
    " of the user's own mailboxes instead."
)
CANT_QUOTE = (
    "Atlas can't check the price of its mailboxes right now, so it can't quote them: ask again"
    " in a few minutes."
)


def available(using: Using, prices: config.PriceList | None, now: float) -> bool:
    """Whether Atlas mailboxes can be quoted now."""
    today = datetime.fromtimestamp(now, UTC).date()
    priced = prices is not None and all(
        prices.price(unit, today) is not None for unit in (MAILBOX_MONTH, DOMAIN_YEAR)
    )
    return priced and atlas_supplied(using) is not None


async def offer(
    using: Using, count: object, months: object, prices: config.PriceList | None, now: float
) -> JsonObject:
    """The quote's mailbox part (its lines, and `mailboxes`: months, domains and the check) for
    `count` mailboxes over `months`, priced by the price check of the exact order. Raises
    QuoteRefused, for the model, when Atlas can't quote them."""
    wanted = _whole(count, "Ask for a whole number of Atlas mailboxes, 1 or more.")
    paid = paid_months(months)
    reach = atlas_supplied(using)
    if prices is None or reach is None or not available(using, prices, now):
        raise QuoteRefused(UNAVAILABLE)
    try:
        check = await _exact_order(reach, wanted)
    except (ProviderError, httpx.HTTPError) as error:
        raise QuoteRefused(CANT_QUOTE) from error
    checked = {
        "at": now,
        "domains": list(check.domains),
        "mailboxes": len(check.mailboxes),
        "mailbox_month": check.mailbox_month,
        "domain_year": check.domain_year,
        "total": check.total,
    }
    today = datetime.fromtimestamp(now, UTC).date()
    return {
        "lines": _lines(checked, paid, prices, today),
        "mailboxes": {"months": paid, "domains": list(check.domains), "check": checked},
    }


def with_months(payload: JsonObject, months: object) -> JsonObject:
    """The quote with its Atlas mailboxes kept for `months`, each checked line and the maximum
    priced again for them, the price check standing. Raises QuoteRefused for a quote without
    mailboxes or months that aren't a whole number, 1 or more (`paid_months`)."""
    if not payload.get("mailboxes"):
        raise QuoteRefused("This quote buys no Atlas mailboxes.")
    paid = paid_months(months)
    lines = [_for(line, paid) if line.get("per") else line for line in payload["lines"]]
    maximum = sum(int(line["most_cost"]) for line in lines)
    return {
        **payload,
        "lines": lines,
        "mailboxes": {**payload["mailboxes"], "months": paid},
        "maximum": maximum,
        "set_aside": atlas_balance.up_to_the_cent(maximum),
    }


async def for_revision(
    plan: Mapping[str, Any],
    was: JsonObject,
    using: Using,
    prices: config.PriceList | None,
    now: float,
) -> JsonObject | None:
    """The mailbox part of the revision `plan` (`sales_quotes.plan_of`, as the rep's words changed
    it) makes of the quote it `was`: None when it buys none (0 mailboxes); the same mailboxes for
    the plan's months, the check standing, while their number is unchanged and the quote isn't
    stale; else checked afresh. Raises QuoteRefused, for the rep."""
    wanted = plan.get("mailboxes")
    if not was.get("mailboxes") or not wanted:
        return None
    lines = cast(list[JsonObject], was["lines"])
    shown = next(int(line["most"]) for line in lines if line["step"] == "mailboxes")
    if wanted == shown and not stale(was, prices, now):
        paid = paid_months(plan.get("months"))
        return {
            "lines": [_for(line, paid) for line in lines if line.get("per")],
            "mailboxes": {**was["mailboxes"], "months": paid},
        }
    return await offer(using, wanted, plan.get("months"), prices, now)


async def _exact_order(reach: Reach, wanted: int) -> Order:
    """The price check of the first pre-warmed domains for sale whose mailboxes come to `wanted`
    or more. Raises QuoteRefused when too few are for sale, ProviderError and httpx errors when
    the supplier doesn't answer."""
    listed = await reach.call(lambda key: instantly_orders.pre_warmed(reach.http, key))
    for_sale = [d.domain for d in listed if d.account_type in instantly_orders.PER_MAILBOX]
    if not for_sale:
        raise QuoteRefused(
            "Atlas has no mailboxes ready to buy right now: ask again later, or send from one of"
            " the user's own mailboxes."
        )
    first = await _checked(reach, for_sale[:wanted])
    domains: list[str] = []
    counted = 0
    for domain in first.domains:
        if counted >= wanted:
            break
        domains.append(domain)
        counted += sum(1 for mailbox in first.mailboxes if mailbox.domain == domain)
    if counted < wanted:
        raise QuoteRefused(
            f"Only {counted:,} Atlas mailboxes are ready to buy right now: ask for {counted:,} or"
            " fewer."
        )
    return first if list(first.domains) == domains else await _checked(reach, domains)


async def _checked(reach: Reach, domains: list[str]) -> Order:
    check = await reach.call(lambda key: instantly_orders.price_check(reach.http, key, domains))
    if not check.valid or not check.mailboxes:
        raise ProviderError("failed", f"The price check refused the order: {check.problem}.")
    return check


def _lines(
    check: JsonObject, months: int, prices: config.PriceList, today: date
) -> list[JsonObject]:
    """The quote's Atlas mailboxes and Mailbox domains lines from the price check."""
    mailbox, domain = prices.price(MAILBOX_MONTH, today), prices.price(DOMAIN_YEAR, today)
    assert mailbox is not None and domain is not None
    made = [
        ("mailboxes", int(check["mailboxes"]), int(check["mailbox_month"]), "month", mailbox),
        ("domains", len(check["domains"]), int(check["domain_year"]), "year", domain),
    ]
    lines: list[JsonObject] = []
    for step, most, supplier_each, per, price in made:
        each = max(supplier_each + price.rep_price - price.supplier_cost, 0)
        line = {
            "step": step,
            "most": most,
            "price_each": each,
            "supplier_cost_each": supplier_each,
            "priced_on": price.dated.isoformat(),
            "listed_each": price.rep_price,
            "listed_supplier_cost_each": price.supplier_cost,
            "per": per,
        }
        lines.append(_for(line, months))
    return lines


def _for(line: JsonObject, months: int) -> JsonObject:
    """A checked line priced for `months`: a mailbox each month, a domain each year they reach."""
    periods = months if line["per"] == "month" else math.ceil(months / 12)
    return {
        **line,
        "periods": periods,
        "most_cost": int(line["most"]) * int(line["price_each"]) * periods,
    }


def paid_months(months: object) -> int:
    """The months Atlas mailboxes are paid for, bought or renewed: any whole number, 1 or more,
    which only the Atlas balance bounds. Raises QuoteRefused, for the model and the rep."""
    return _whole(months, "Keep Atlas mailboxes for a whole number of months, 1 or more.")


def _whole(value: object, refused: str) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or value < 1:
        raise QuoteRefused(refused)
    return value
