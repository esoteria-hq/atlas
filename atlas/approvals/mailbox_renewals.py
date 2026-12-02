"""Renewing a purchase of Atlas mailboxes on a Sales quote (`.scratch/stackless/spec.md`, Atlas
mailboxes): a week before a placed order's mailboxes end, Atlas offers to keep them for more months
(`offer`, from the order's own job, `mailbox_ends`), and while they haven't ended the rep can ask
for that quote again whenever none is waiting (`asked_for`): one they dismissed, or whose Pay
failed, never keeps them from being renewed. The renewal quote is a `sales.quote` card like
any other: click-only, Pay held back while it is stale or more than the balance. Its lines are the
order's Atlas mailboxes for the months the rep chooses (1, 3 or 12 on the card, `with_months`, or
any number in words, `revised`) and, when those months reach into a year of their domains not yet
paid for, its Mailbox domains for each such year. The supplier publishes no price check for
renewing what it sold, so both are priced from the price list's dated entries in effect (config.yaml
`price_list`: `instantly_mailbox_month`, `instantly_domain_year`), at the rep's price there, never
by the model. It can be paid until the mailboxes end, unless a price it was priced with changes.

Paying it (`pay`) sets the maximum aside, charges the months and domain years at once (never
refunded), moves the mailboxes' end on and has the order's job follow the new end, in one write.
Renewing at the supplier is not asking it anything: Instantly bills Esoteria monthly for the
mailboxes until they are cancelled, so they stay as long as Atlas doesn't cancel them, which an end
reached unrenewed does (`mailbox_ends`)."""

import math
import sqlite3
from datetime import UTC, datetime
from typing import cast

from atlas import config
from atlas.approvals.mailbox_orders import day_of, months_on
from atlas.approvals.mailbox_quotes import paid_months
from atlas.approvals.sales_quotes import (
    PLANNED,
    NoLongerSending,
    QuoteRefused,
    balance_short,
    dollars,
    months,
    propose,
)
from atlas.connections.reach import Using
from atlas.integrations.instantly_orders import DOMAIN_YEAR, MAILBOX_MONTH, PROVIDER
from atlas.store import approvals as cards
from atlas.store import atlas_balance, atlas_mailbox_renewals, atlas_mailboxes
from atlas.store.approvals import Card, JsonObject
from atlas.store.atlas_mailbox_renewals import Renewal
from atlas.store.atlas_mailboxes import AtlasMailbox, Order
from atlas.store.db import transaction
from atlas.store.lifecycles import APPROVALS

CANT_PRICE = "Atlas can't price renewing its mailboxes right now: ask again in a few minutes."
# A renewal quote's card's first line, Atlas's own.
HEADING = "Renew your Atlas mailboxes"
WAITS = (
    "A renewal quote for the user's Atlas mailboxes already waits on its card: the user renews them"
    " there with Pay and renew, choosing the months on it or with its Change."
)
ENDED = (
    "The user's Atlas mailboxes have ended, or the user has none, so there's nothing to renew. New"
    " ones are bought on a Sales quote with its mailboxes."
)


def offer(
    order: Order,
    live: list[AtlasMailbox],
    prices: config.PriceList | None,
    *,
    available: int,
    now: float,
) -> JsonObject | None:
    """The renewal quote's payload for the order's mailboxes still the rep's (`live`), kept a
    month more at today's prices, with the rep's `available` balance; None while the price list
    prices no mailbox month or domain year today."""
    renewing = _priced_at(prices, now)
    if renewing is None:
        return None
    renewing |= {
        "order_id": order.id,
        "ends_at": max(mailbox.ends_at for mailbox in live),
        "from": order.asked_at,
        "paid_months": max(mailbox.months for mailbox in live),
        "mailboxes": len(live),
        "domains": len({mailbox.domain for mailbox in live}),
    }
    return _payload(renewing, 1, available)


def with_months(payload: JsonObject, months: object) -> JsonObject:
    """The renewal quote for `months` instead, at the prices it was made with (the card's months
    buttons). Raises QuoteRefused for months that are not a whole number, 1 or more."""
    return _payload(payload["renewing"], paid_months(months), int(payload["balance"]))


def waiting(database: sqlite3.Connection, order_id: str, ends_at: float) -> list[Card]:
    """The renewal quotes for the order's end `ends_at` still waiting on the rep, or being paid."""
    found = (
        cards.find_card(database, offer.quote_id)
        for offer in atlas_mailbox_renewals.offers_for(database, order_id, ends_at)
    )
    return [
        card for card in found if card is not None and card.status in APPROVALS.group("in_play")
    ]


def asked_for(
    database: sqlite3.Connection,
    *,
    session_id: str,
    tool_call_id: str,
    months: object,
    prices: config.PriceList | None,
    now: float,
) -> list[Card]:
    """The rep asked to renew their Atlas mailboxes: a fresh renewal quote, a card in their chat
    beside the step `tool_call_id`, for each purchase whose mailboxes haven't ended and have no
    renewal quote waiting, priced from the price list as Atlas's own a week out is, for `months`
    (None: one). Raises QuoteRefused, for the model, when there is none to make: a renewal already
    waits (`WAITS`), the mailboxes have ended or there are none (`ENDED`), months that aren't a
    whole number, 1 or more, or
    the price list prices none today."""
    live = _live(database)
    if not live:
        raise QuoteRefused(ENDED)
    due = [(order, mine) for order, mine in live if not waiting(database, order.id, _end(mine))]
    if not due:
        raise QuoteRefused(WAITS)
    available = atlas_balance.read(database).available
    payloads: list[tuple[Order, JsonObject]] = []
    for order, mine in due:
        payload = offer(order, mine, prices, available=available, now=now)
        if payload is None:
            raise QuoteRefused(CANT_PRICE)
        payloads.append((order, payload if months is None else with_months(payload, months)))
    made: list[Card] = []
    with transaction(database):
        for order, payload in payloads:
            card = propose(
                database, session_id=session_id, tool_call_id=tool_call_id, payload=payload, now=now
            )
            cards.set_heading(database, card.id, HEADING)
            renewing = cast(JsonObject, payload["renewing"])
            atlas_mailbox_renewals.offered(
                database, card.id, order.id, renews=float(renewing["ends_at"]), at=now, asked=True
            )
            made.append(card)
    return made


def told_the_model(payload: JsonObject) -> JsonObject:
    """What the renewal quote's step gives the model: `quoted`, its months and figures as priced
    now, and `message`, which the step shows the rep too, so it leaves those to the card, whose
    months change after."""
    renewing = cast(JsonObject, payload["renewing"])
    count, ends = int(renewing["mailboxes"]), day_of(float(renewing["ends_at"]))
    kept = months(int(payload["mailboxes"]["months"]))
    return {
        "quoted": f"Renewing them for {kept}, up to {dollars(int(payload['maximum']))}.",
        "message": (
            f"Atlas proposed renewing the user's {count:,} Atlas mailboxes, which end on {ends}."
            " It waits on its card for the user's Pay and renew, a click; the user changes the"
            " months on the card or with its Change. Nothing is charged before then. Unrenewed,"
            " they end that day and any campaign still sending from them pauses."
        ),
    }


def _live(database: sqlite3.Connection) -> list[tuple[Order, list[AtlasMailbox]]]:
    """Each placed purchase with mailboxes that haven't ended, and those mailboxes."""
    by_order: dict[str, list[AtlasMailbox]] = {}
    for mailbox in atlas_mailboxes.mailboxes(database):
        if mailbox.state in atlas_mailboxes.LIVE:
            by_order.setdefault(mailbox.order_id, []).append(mailbox)
    found = (
        (atlas_mailboxes.find_order(database, order_id), mine)
        for order_id, mine in by_order.items()
    )
    return [(order, mine) for order, mine in found if order is not None and order.state == "placed"]


def _end(live: list[AtlasMailbox]) -> float:
    return max(mailbox.ends_at for mailbox in live)


def revised(
    payload: JsonObject,
    plan: dict[str, object],
    prices: config.PriceList | None,
    *,
    available: int,
    now: float,
) -> JsonObject:
    """The renewal quote as the rep's words changed its plan (`sales_quotes.plan_of`): only its
    months, priced afresh at today's prices. Raises QuoteRefused, in the rep's words, for any
    other change, or while Atlas can't price it."""
    renewing = cast(JsonObject, payload["renewing"])
    if any(plan.get(step) for step in PLANNED) or plan.get("mailboxes") != renewing["mailboxes"]:
        raise QuoteRefused(
            f"This renews your {renewing['mailboxes']:,} Atlas mailboxes: say for how many months,"
            " or ask Atlas for a new quote for anything else."
        )
    today = _priced_at(prices, now)
    if today is None:
        raise QuoteRefused(CANT_PRICE)
    return _payload({**renewing, **today}, paid_months(plan.get("months")), available)


def pay(card: Card, using: Using) -> Card:
    """The rep's Pay and renew on an approved (`sending`) renewal quote, in one write: its maximum
    set aside, the months and domain years charged inside it, the mailboxes' end moved on (the
    order's job following the new end) and the card done; or the card failed, nothing set aside,
    when the balance no longer covers it or the mailboxes ended or were renewed meanwhile."""
    database, now = using.database, using.clock().timestamp()
    payload = card.payload
    renewing = cast(JsonObject, payload["renewing"])
    months = int(payload["mailboxes"]["months"])
    lines = {str(line["step"]): line for line in payload["lines"]}
    order = atlas_mailboxes.find_order(database, str(renewing["order_id"]))
    try:
        with transaction(database):
            mine = atlas_mailboxes.mailboxes(database, order.id) if order else []
            live = [mailbox for mailbox in mine if mailbox.state in atlas_mailboxes.LIVE]
            if order is None or not live:
                raise _NotRenewed("Your Atlas mailboxes ended before this was paid")
            if max(mailbox.ends_at for mailbox in live) != renewing["ends_at"]:
                raise _NotRenewed("Your Atlas mailboxes were renewed already")
            atlas_balance.hold(database, card.id, int(payload["maximum"]), at=now)
            renewal = _renewed(database, card, order, live, lines, months, now)
            said = (
                f"The user pressed Pay and renew: {dollars(int(payload['maximum']))} of the Atlas"
                f" balance paid to keep their {len(live):,} Atlas mailboxes until"
                f" {day_of(renewal.ends_at)}."
            )
            paid = cards.finish(database, card.id, "sent", outcome={"said": said})
            if paid is None:
                raise NoLongerSending()
    except atlas_balance.BalanceShort:
        return balance_short(database, card, int(payload["set_aside"]), "Choose fewer months.")
    except _NotRenewed as why:
        problem = f"{why}, so nothing was charged."
        return cards.finish(database, card.id, "failed", problem=problem) or card
    except NoLongerSending:
        return cards.find_card(database, card.id) or card
    return paid


def _renewed(
    database: sqlite3.Connection,
    card: Card,
    order: Order,
    live: list[AtlasMailbox],
    lines: dict[str, JsonObject],
    months: int,
    now: float,
) -> Renewal:
    """Charge the renewal's lines and move the mailboxes' end on, inside the paying write."""
    domains = sorted({mailbox.domain for mailbox in live})
    charged = {step: int(line["most_cost"]) for step, line in lines.items()}
    for amount in charged.values():
        if amount:
            atlas_balance.charge(
                database,
                card.id,
                amount,
                provider=PROVIDER,
                reference=", ".join(domains),
                at=now,
            )
    total = max(mailbox.months for mailbox in live) + months
    ends_at = months_on(order.asked_at, total)
    atlas_mailboxes.renewed(database, order.id, months=total, ends_at=ends_at)
    renewal = Renewal(
        order.id,
        months,
        len(live),
        len(domains) if "domains" in lines else 0,
        charged.get("mailboxes", 0),
        charged.get("domains", 0),
        ends_at,
    )
    atlas_mailbox_renewals.paid(database, card.id, renewal, at=now)
    return renewal


class _NotRenewed(Exception):
    """The mailboxes can't be renewed by this quote any more; the message says why."""


def _priced_at(prices: config.PriceList | None, now: float) -> JsonObject | None:
    """A mailbox month's and a domain year's prices in effect on `now`'s day, as a renewal quote
    keeps them; None while either has none."""
    today = datetime.fromtimestamp(now, UTC).date()
    mailbox = prices.price(MAILBOX_MONTH, today) if prices else None
    domain = prices.price(DOMAIN_YEAR, today) if prices else None
    if mailbox is None or domain is None:
        return None
    return {
        "prices": {
            "mailboxes": _price(mailbox),
            "domains": _price(domain),
        }
    }


def _price(price: config.UnitPrice) -> JsonObject:
    return {
        "price_each": price.rep_price,
        "supplier_cost_each": price.supplier_cost,
        "priced_on": price.dated.isoformat(),
    }


def _payload(renewing: JsonObject, months: int, balance: int) -> JsonObject:
    """The renewal quote renewing for `months`: its lines, total, the end it renews to, and the
    balance it is shown with; payable until the mailboxes end."""
    lines = _lines(renewing, months)
    maximum = sum(int(line["most_cost"]) for line in lines)
    until = months_on(float(renewing["from"]), int(renewing["paid_months"]) + months)
    return {
        "who": f"your {int(renewing['mailboxes']):,} Atlas mailboxes",
        "renewing": {**renewing, "until": until},
        "mailboxes": {"months": months},
        "lines": lines,
        "maximum": maximum,
        "set_aside": atlas_balance.up_to_the_cent(maximum),
        "balance": balance,
        "price_list": max(str(line["priced_on"]) for line in lines),
        "expires_at": float(renewing["ends_at"]),
    }


def _lines(renewing: JsonObject, months: int) -> list[JsonObject]:
    """The mailboxes for `months`, and their domains for each year those months reach into that
    the months paid so far don't."""
    paid = int(renewing["paid_months"])
    years = math.ceil((paid + months) / 12) - math.ceil(paid / 12)
    prices = cast(JsonObject, renewing["prices"])
    made = [("mailboxes", int(renewing["mailboxes"]), "month", months)]
    if years:
        made.append(("domains", int(renewing["domains"]), "year", years))
    return [
        {
            "step": step,
            "most": most,
            **prices[step],
            "listed_each": prices[step]["price_each"],
            "listed_supplier_cost_each": prices[step]["supplier_cost_each"],
            "per": per,
            "periods": periods,
            "most_cost": most * int(prices[step]["price_each"]) * periods,
        }
        for step, most, per, periods in made
    ]
