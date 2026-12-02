"""Sales quotes (`sales.quote` on the wire, shown as the Quote card): Atlas's offer to supply a
stated piece of sales work itself, for no more than a stated dollar amount
(`.scratch/stackless/spec.md`). The model gives only the plan, each step and how many at most, and
for a campaign Atlas runs what it sends (`sending`: the rep's connected mailbox, the Atlas
mailboxes the quote buys, `atlas_sending`, or those the rep already has, `owned_sending`; the
emails each person gets over how many days); the
engine prices every line from the
server's price list (`priced`), so a figure the model writes never reaches a quote, and a
campaign's quote carries the footer its emails end with, from the rep's business address
(`atlas.business_address`), without which it isn't proposed. Its Atlas mailboxes and their
domains are priced by the supplier's own price check of the exact order instead
(`mailbox_quotes`), for the months the rep chooses.
The card has no rep connection: it is Atlas's own service. Nothing is set aside or done before the
rep presses Pay and start, a click only, and never while the quote has gone stale (`stale`: a day
after Atlas priced it, or once a price it was priced with is no longer the one in effect), Atlas's
lookups are paused, the balance doesn't cover it, or it could use more records (`records_most`)
than the Profile's Blitz share has left this month once the paid quotes keep theirs
(`approvals.blitz_share`); a waiting card is shown again whenever why changes
(`waiting_held_back`). Change in words rewrites only its plan (`plan_of`), which Atlas prices
afresh into a new revision (`requoted`), payable for another day.

Paying (`pay`) sets the maximum aside from the rep's Atlas balance and marks the card done in one
write, refused when the balance no longer covers it, so the task that proposed it carries on at
once with the accepted quote in its Task note (`action_reviews.settle`); a Pay pressed while that
task is still replying waits for the reply to end (`replied`), so the task waits on the card and
the work still runs. Each of Atlas's lookups for that task, or its Subagents, then needs a quote
still covering it (`covering`), claims its room on the line before asking (`ask`), so lookups at
once together never pass it, and charges what was found inside the quote's maximum (`charge`), or
ends `uncharged` when its answer was lost. Once the task ends, or the campaign it funds launches
(`store.stackless_campaigns.launched`; from then it covers no more lookups), and no lookup is still
asking, the quote settles (`settle_ended`, `settle`): its charges' exact sum is rounded once to the
cent, the rest goes back, and the card's outcome becomes the receipt, which says when the work
stopped before it finished (the rep's Stop, or the task failed). Its Atlas mailboxes are bought
at once on Pay (`mailbox_orders`), their months charged then and never refunded; a quote whose
mailbox order is still asking or unknown doesn't settle until the order is known.
"""

import asyncio
import sqlite3
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any, cast

from atlas import business_address, config
from atlas.approvals import blitz_share, mailbox_orders
from atlas.connections.reach import Using
from atlas.integrations import blitz, instantly_orders
from atlas.store import action_reviews, atlas_balance, stackless_campaigns, tasks
from atlas.store import approvals as cards
from atlas.store import sales_quotes as lookups
from atlas.store.approvals import Card, JsonObject
from atlas.store.db import transaction
from atlas.store.lifecycles import TASKS

# A quote can be paid for a day after Atlas prices it.
EXPIRES_AFTER = 24 * 3600
# Why a quote has gone stale, on its card.
A_DAY_OLD = (
    "This quote has gone stale: Atlas priced it more than a day ago. Ask Atlas for a fresh quote."
)
PRICES_CHANGED = (
    "This quote has gone stale: Atlas's prices have changed since. Ask Atlas for a fresh quote."
)
# The most emails a campaign Atlas runs sends each person: a campaign plan's longest sequence.
EMAILS_MOST = 20
# A campaign's quote needs the rep's business address for its footer, which the law requires.
NEEDS_ADDRESS = (
    "Atlas needs the user's company name and business postal address before it can quote a"
    " campaign: by law every email ends with them and a reply-stop line. Ask the user for both"
    " once, in one message; when they answer, save them with SaveBusinessAddress and propose"
    " the quote again."
)
# Atlas restarted between the rep's Pay and setting the money aside.
UNPAID = (
    "Atlas restarted before setting anything aside, so nothing was paid: ask for the quote again."
)


@dataclass(frozen=True)
class Step:
    """A step of Atlas-supplied work a quote prices: its words on the card, the price list's unit
    for each one (None: free, never charged), and how its line counts. A search's line counts
    what it found (a search finding nothing costs nothing); a per-person lookup's counts each
    person looked up, found or not. A checked step's line is priced by the supplier's own price
    check of the exact order, a month or a year at a time, never from the plan's lines: Atlas
    mailboxes and their domains (`mailbox_quotes`)."""

    what: str
    unit: str | None
    searches: bool = False
    checked: bool = False


# In the order the card lists them.
STEPS: Mapping[str, Step] = {
    "companies": Step("Find companies", blitz.RESULT, searches=True),
    "people": Step("Find people", blitz.RESULT, searches=True),
    "work_emails": Step("Find work emails", blitz.RESULT),
    "phones": Step("Find phones", blitz.RESULT),
    "jobs": Step("Find job postings", blitz.RESULT, searches=True),
    "enrichment": Step("Enrich records", blitz.RESULT),
    "mailboxes": Step("Atlas mailboxes", instantly_orders.MAILBOX_MONTH, checked=True),
    "domains": Step("Mailbox domains", instantly_orders.DOMAIN_YEAR, checked=True),
    "research_and_writing": Step("Research and writing", None),
}
# The steps a plan's lines give: every one but the checked.
PLANNED = [step for step, each in STEPS.items() if not each.checked]


class QuoteRefused(ValueError):
    """The plan can't be quoted; the message says why, for the model."""


def dollars(micro: int) -> str:
    """Millionths of a dollar as the rep reads them: "$1,000.00", "$0.03", "$0.025"."""
    if micro % atlas_balance.CENT == 0:
        return f"${micro / 1_000_000:,.2f}"
    whole, fraction = divmod(micro, 1_000_000)
    return f"${whole:,}.{fraction:06d}".rstrip("0")


def priced(
    who: str,
    plan: Sequence[tuple[str, int]],
    prices: config.PriceList,
    *,
    available: int,
    now: float,
    sending: JsonObject | None = None,
    mailboxes: JsonObject | None = None,
) -> JsonObject:
    """The quote's payload for `plan` (each step and how many at most), every line priced from
    `prices` as they stand today (a free step at nothing), in the card's order, with the rep's
    `available` balance; for a campaign Atlas runs, its `sending` (made by `sending`) and the
    footer every email ends with, from the rep's business address; and its Atlas `mailboxes`, as
    the price check priced them (`mailbox_quotes.offer`). Raises QuoteRefused for a step that has
    no price yet, for a plan of free steps only, which needs no quote, or for a campaign without
    the rep's business address."""
    today = datetime.fromtimestamp(now, UTC).date()
    order = list(STEPS)
    lines = [_priced_line(step, most, prices, today) for step, most in plan]
    lines += cast(list[JsonObject], mailboxes["lines"]) if mailboxes else []
    lines.sort(key=lambda line: order.index(str(line["step"])))
    if all(line["priced_on"] is None for line in lines):
        raise QuoteRefused(
            "Research and writing is free, so it needs no quote: quote the steps Atlas looks up."
        )
    maximum = sum(int(line["most_cost"]) for line in lines)
    return {
        **(_sends(sending) if sending else {}),
        **({"mailboxes": mailboxes["mailboxes"]} if mailboxes else {}),
        "who": who,
        "lines": lines,
        "maximum": maximum,
        "set_aside": atlas_balance.up_to_the_cent(maximum),
        "balance": available,
        # The price list's version it was priced with: its newest price's date.
        "price_list": max(str(line["priced_on"]) for line in lines if line["priced_on"]),
        "expires_at": now + EXPIRES_AFTER,
    }


def sending(mailbox: str, connection_id: str, emails: object, over_days: object) -> JsonObject:
    """What a campaign Atlas runs sends, as its quote keeps it: from the rep's connected
    `mailbox` (its connection), how many emails each person gets and over how many days. Raises
    QuoteRefused for a count past what a campaign plan holds."""
    return {"mailbox": mailbox, "connection_id": connection_id, **_sequence(emails, over_days)}


def atlas_sending(emails: object, over_days: object) -> JsonObject:
    """What a campaign Atlas runs from the quote's own Atlas mailboxes sends, as its quote keeps
    it: how many emails each person gets over how many days; the mailboxes are the ones the quote
    buys (`store.stackless_campaigns` reads them once bought). Raises QuoteRefused as `sending`."""
    return {"atlas_mailboxes": True, **_sequence(emails, over_days)}


def owned_sending(
    addresses: Sequence[str], connection_id: str, emails: object, over_days: object
) -> JsonObject:
    """What a campaign Atlas runs from the Atlas mailboxes the rep already has (`addresses`,
    bought in the Atlas-supplied workspace `connection_id` on an earlier quote) sends, as its quote
    keeps it; it buys none of them again. Raises QuoteRefused as `sending`."""
    return {
        "atlas_mailboxes": True,
        "owned": list(addresses),
        "connection_id": connection_id,
        **_sequence(emails, over_days),
    }


def _sequence(emails: object, over_days: object) -> JsonObject:
    if not isinstance(emails, int) or isinstance(emails, bool) or not 1 <= emails <= EMAILS_MOST:
        raise QuoteRefused(f"Each person gets 1 to {EMAILS_MOST} emails.")
    if not isinstance(over_days, int) or isinstance(over_days, bool) or over_days < 0:
        raise QuoteRefused("The emails go out over a whole number of days, 0 or more.")
    return {"emails": emails, "over_days": over_days}


def _sends(sending: JsonObject) -> JsonObject:
    """A quote's campaign part: its sending, and the footer from the rep's business address."""
    address = business_address.business_address()
    if address is None:
        raise QuoteRefused(NEEDS_ADDRESS)
    return {"sending": sending, "footer": business_address.footer(address)}


def _priced_line(step: str, most: int, prices: config.PriceList, today: date) -> JsonObject:
    unit = STEPS[step].unit
    if unit is None:
        free = {"price_each": 0, "supplier_cost_each": 0, "priced_on": None, "most_cost": 0}
        return {"step": step, "most": most, **free}
    price = prices.price(unit, today)
    if price is None:
        raise QuoteRefused(f"Atlas has no price for “{STEPS[step].what}” yet, so it can't quote.")
    return {
        "step": step,
        "most": most,
        "price_each": price.rep_price,
        "supplier_cost_each": price.supplier_cost,
        "priced_on": price.dated.isoformat(),
        "most_cost": most * price.rep_price,
    }


def plan_of(payload: JsonObject) -> dict[str, str | int]:
    """The quote's plan as Change in words rewrites it: who it's for, how many at most for every
    step, in the card's order (0: a step it leaves out), for a campaign Atlas runs how many
    emails each person gets over how many days (never the mailbox it sends from), and for Atlas
    mailboxes how many and for how many months. It carries no price: Atlas prices the plan the
    words give (`requoted`, its mailboxes checked afresh by `mailbox_quotes.for_revision`)."""
    most = {str(line["step"]): int(line["most"]) for line in payload["lines"]}
    plan: dict[str, str | int] = {
        "who": str(payload["who"]),
        **{step: most.get(step, 0) for step in PLANNED},
    }
    if sends := payload.get("sending"):
        plan.update(emails=int(sends["emails"]), over_days=int(sends["over_days"]))
    if bought := payload.get("mailboxes"):
        plan.update(mailboxes=most["mailboxes"], months=int(bought["months"]))
    return plan


def requoted(
    plan: Mapping[str, str | int],
    prices: config.PriceList | None,
    *,
    available: int,
    now: float,
    was: JsonObject,
    mailboxes: JsonObject | None = None,
) -> JsonObject:
    """The quote's new revision: `plan` (`plan_of`, as the rep's words changed it) priced afresh
    from `prices` as they stand today, payable for a day from `now`, with its Atlas `mailboxes`
    as `mailbox_quotes.for_revision` priced them (None: it buys none); a campaign the quote `was`
    still sends from its mailbox. Raises QuoteRefused, in the rep's words, for a plan Atlas can't
    quote."""
    if prices is None or not blitz.lookups_configured():
        raise QuoteRefused("Atlas can't quote its own work right now: ask again later.")
    most_allowed = config.prospects().max_per_list
    steps = [(step, int(plan[step])) for step in PLANNED if int(plan[step])]
    if any(not 0 < most <= most_allowed for _, most in steps):
        raise QuoteRefused(f"Each step can be up to {most_allowed:,}: ask for fewer.")
    who = str(plan["who"]).strip()
    if not (steps or mailboxes) or not who:
        raise QuoteRefused("Say who it's for and what to find: a quote needs both.")
    return priced(
        who,
        steps,
        prices,
        available=available,
        now=now,
        sending=_kept_sending(was, plan, mailboxes),
        mailboxes=mailboxes,
    )


def _kept_sending(
    was: JsonObject, plan: Mapping[str, str | int], mailboxes: JsonObject | None
) -> JsonObject | None:
    """The revision's sending: from the mailbox the quote `was` sends from, the sequence as the
    plan says. Raises QuoteRefused for a campaign sending from Atlas mailboxes it no longer buys."""
    sends = was.get("sending")
    if not sends:
        return None
    if not sends.get("atlas_mailboxes"):
        return sending(sends["mailbox"], sends["connection_id"], plan["emails"], plan["over_days"])
    if sends.get("owned") is not None:
        return owned_sending(
            sends["owned"], sends["connection_id"], plan["emails"], plan["over_days"]
        )
    if mailboxes is None:
        raise QuoteRefused(
            "This campaign sends from the Atlas mailboxes the quote buys: say how many to buy."
        )
    return atlas_sending(plan["emails"], plan["over_days"])


def summary(payload: JsonObject) -> str:
    """The quote in one line: "Find work emails, up to 25; Atlas mailboxes, 6 for 1 month"; a
    renewal quote's "Renew Atlas mailboxes, 6 for 1 month"."""
    said = "; ".join(_summed(line, payload) for line in payload["lines"])
    return f"Renew {said}" if payload.get("renewing") else said


def _summed(line: JsonObject, payload: JsonObject) -> str:
    what, most = STEPS[line["step"]].what, int(line["most"])
    if line["step"] == "mailboxes":
        return f"{what}, {most:,} for {months(int(payload['mailboxes']['months']))}"
    return f"{what}, {most:,}" if STEPS[line["step"]].checked else f"{what}, up to {most:,}"


def months(count: int) -> str:
    """ "1 month", "3 months"."""
    return "1 month" if count == 1 else f"{count:,} months"


def atlas_mailboxes(payload: JsonObject) -> int:
    """How many Atlas mailboxes the quote's campaign sends from: those it buys (its line's most:
    the mailboxes in the order the price check priced), or with none bought those the rep already
    has that it names; 0 when it sends from none."""
    lines = cast(list[JsonObject], payload["lines"])
    owned = cast(JsonObject, payload.get("sending") or {}).get("owned")
    bought = next((int(line["most"]) for line in lines if line["step"] == "mailboxes"), 0)
    return len(cast(list[str], owned)) if owned is not None else bought


def propose(
    database: sqlite3.Connection,
    *,
    session_id: str,
    tool_call_id: str,
    payload: JsonObject,
    now: float,
) -> Card:
    """A pending Quote card. It acts in no connection of the rep's: it is Atlas's own service."""
    return cards.create_card(
        database,
        session_id=session_id,
        tool_call_id=tool_call_id,
        connection_id=None,
        account="Atlas",
        kind="sales.quote",
        payload=payload,
        summary=summary(payload),
        now=now,
    )


@dataclass(frozen=True)
class PayingNow:
    """What a waiting quote's Pay and start depends on, as it stands: the Atlas balance available,
    the server's price list (None when it has none), the time, the records the Profile's Blitz
    share has left this month once the paid quotes not yet settled keep the rest of theirs (None
    without a share), and when the pause on Atlas's lookups ends (None while they aren't)."""

    available: int
    prices: config.PriceList | None
    now: float
    share_left: int | None = None
    paused_until: float | None = None


def paying_now(database: sqlite3.Connection, now: float) -> PayingNow:
    share = config.blitz_share()
    share_left = (
        share.records_a_month - blitz_share.used(database, now) - _kept(database) if share else None
    )
    available = atlas_balance.read(database).available
    paused = blitz_share.paused_until(database, now)
    return PayingNow(available, config.price_list(), now, share_left, paused)


def records_most(payload: JsonObject) -> int:
    """The most records of Blitz's the quote can use: every line Blitz finds for, at its most
    (each find is one record, and charges never pass the quote's maximum)."""
    return sum(
        int(line["most"]) for line in payload["lines"] if STEPS[line["step"]].unit == blitz.RESULT
    )


def _kept(database: sqlite3.Connection) -> int:
    """The records the paid quotes not yet settled may still use: each one's most less what its
    lookups were charged."""
    kept = 0
    for quote_id in atlas_balance.open_holds(database):
        card = cards.find_card(database, quote_id)
        if card is None or card.kind != "sales.quote":
            continue
        charged = sum(tally.records for tally in lookups.tallies(database, quote_id).values())
        kept += max(records_most(card.payload) - charged, 0)
    return kept


def stale(payload: JsonObject, prices: config.PriceList | None, now: float) -> str | None:
    """Why the quote has gone stale, so it can't be paid: Atlas priced it a day ago or more, or
    a price it was priced with is no longer the one in effect (a newer entry, or one changed or
    gone); None while it can still be paid at its prices."""
    if now >= float(payload["expires_at"]):
        return A_DAY_OLD
    today = datetime.fromtimestamp(now, UTC).date()
    for line in payload["lines"]:
        unit = STEPS[line["step"]].unit
        if unit is None:
            continue
        price = prices.price(unit, today) if prices else None
        # A checked line's price each is the supplier's: it keeps the price list's it was made with.
        listed = int(line.get("listed_each", line["price_each"]))
        supplier = (
            line.get("listed_supplier_cost_each")
            if STEPS[line["step"]].checked
            else line["supplier_cost_each"]
        )
        if price is None or (price.dated.isoformat(), price.rep_price, price.supplier_cost) != (
            line["priced_on"],
            listed,
            supplier,
        ):
            return PRICES_CHANGED
    return None


def held_back(payload: JsonObject, paying: PayingNow) -> str | None:
    """Why Pay can't be pressed now, in plain words; None when it can. Gone stale comes first (a
    fresh quote is priced again anyway), then Atlas's lookups paused (for a quote that looks
    something up), then a maximum past the
    balance (more than it held when Atlas quoted, or no longer covered by what it has gone down
    to since), then more records than the Profile's Blitz share has left this month."""
    if reason := stale(payload, paying.prices, paying.now):
        return reason
    if paying.paused_until is not None and records_most(payload):
        return blitz_share.paused(paying.paused_until, paying.now)
    set_aside, available = int(payload["set_aside"]), paying.available
    if set_aside > available:
        if set_aside <= int(payload["balance"]):
            return (
                f"Your Atlas balance has gone down to {dollars(available)} since this quote, so it"
                f" no longer covers the {dollars(set_aside)} it sets aside: ask Atlas for fewer."
            )
        return f"That's more than your Atlas balance of {dollars(available)}: ask Atlas for fewer."
    return _past_the_share(payload, paying)


def _past_the_share(payload: JsonObject, paying: PayingNow) -> str | None:
    """Why the quote could use more records than the Profile's Blitz share has left this month;
    None when it fits."""
    left, wanted = paying.share_left, records_most(payload)
    if left is None or wanted <= left:
        return None
    if left <= 0:
        return blitz_share.used_up(paying.now)
    return (
        f"This quote could use up to {wanted:,} of Atlas's lookups, more than the {left:,} left of"
        " your share this month: ask Atlas for fewer."
    )


def unpayable(database: sqlite3.Connection, payload: JsonObject, *, now: float) -> str | None:
    """Why the quote can't be paid as things stand `now`; None when it can."""
    return held_back(payload, paying_now(database, now))


def waiting_held_back(database: sqlite3.Connection, *, now: float) -> list[tuple[Card, str | None]]:
    """Each Quote card waiting for the rep, oldest first, with why Pay is held back on it `now`
    (`held_back`: gone stale, Atlas's lookups paused, the balance or the Blitz share short), None
    while it can be pressed."""
    rows = database.execute(
        "SELECT id FROM approvals WHERE kind = 'sales.quote' AND status = 'pending'"
        " ORDER BY created_at, rowid"
    ).fetchall()
    waiting = [card for (card_id,) in rows if (card := cards.find_card(database, card_id))]
    paying = paying_now(database, now) if waiting else None
    return [(card, held_back(card.payload, paying)) for card in waiting if paying]


# How often Pay pressed while Atlas is still replying looks again for the reply's end, in seconds.
_WHILE_REPLYING = 0.1


async def replied(database: sqlite3.Connection, card: Card) -> None:
    """Wait while the task that proposed the quote is still running: Pay pressed while Atlas is
    still replying sets nothing aside until the run ends, so its task then waits on this card and
    paying carries it on at once, the work Pay started running before the quote settles."""
    while (task := action_reviews.task_for(database, card.id)) and task.status == "running":  # noqa: ASYNC110 - the task's status lives in the database, which nothing signals
        await asyncio.sleep(_WHILE_REPLYING)  # noqa: TID251 - polls a state that nothing signals


def pay(card: Card, using: Using) -> Card:
    """The rep's Pay and start on an approved (`sending`) quote: its maximum set aside, rounded up
    to the cent, and the card done, in one write; or the card failed, with nothing set aside, when
    the balance no longer covers it."""
    database, now = using.database, using.clock().timestamp()
    set_aside = int(card.payload["set_aside"])
    said = (
        f"The user pressed Pay and start: {dollars(set_aside)} of the Atlas balance is set aside"
        " for this quote. Carry on with the work it covers now."
    )
    try:
        with transaction(database):
            atlas_balance.hold(database, card.id, int(card.payload["maximum"]), at=now)
            paid = cards.finish(database, card.id, "sent", outcome={"said": said})
            if paid is None:
                raise NoLongerSending()
    except atlas_balance.BalanceShort:
        return balance_short(database, card, set_aside, "Ask Atlas for a smaller quote.")
    except NoLongerSending:
        return cards.find_card(database, card.id) or card
    return paid


class NoLongerSending(Exception):
    """A restart settled the card meanwhile, so Pay sets nothing aside for it (`pay`, and a
    renewal quote's)."""


def balance_short(database: sqlite3.Connection, card: Card, set_aside: int, ask: str) -> Card:
    """The quote failed, nothing set aside: the Atlas balance no longer covers its `set_aside`;
    `ask`, what the rep can ask for instead."""
    available = atlas_balance.read(database).available
    problem = (
        f"Your Atlas balance of {dollars(available)} no longer covers its {dollars(set_aside)},"
        f" so nothing was set aside. {ask}"
    )
    return cards.finish(database, card.id, "failed", problem=problem) or card


@dataclass(frozen=True)
class Covering:
    """An accepted quote that still covers a step of the work: its line's most and price each,
    how much of it is used so far (a search's line: what it found; a per-person lookup's: each
    person looked up), and how much the lookups still asking have claimed."""

    quote_id: str
    step: str
    most: int
    price_each: int
    used: int
    asking: int = 0

    @property
    def room(self) -> int:
        return max(self.most - self.used - self.asking, 0)


def covering(database: sqlite3.Connection, task: tasks.Task, step: str) -> Covering | None:
    """The accepted, unsettled quote of `task`'s family (the task that proposed it, the task it
    was delegated from, and their Subagents) whose line covers `step`, the one with room left
    first; None when there is none. A quote whose campaign has launched covers nothing more: it
    settles at the next look (`settle_ended`)."""
    family = [t.id for t in tasks.with_subagents(database, tasks.root(database, task).id)]
    marks = ",".join("?" for _ in family)
    rows = database.execute(
        "SELECT a.id FROM approvals a JOIN action_reviews r ON r.card_id = a.id"
        f" WHERE a.kind = 'sales.quote' AND a.status = 'sent' AND r.task_id IN ({marks})"
        " ORDER BY a.created_at, a.rowid",
        family,
    ).fetchall()
    held = set(atlas_balance.open_holds(database))
    found = [
        line
        for (quote_id,) in rows
        if quote_id in held
        and not stackless_campaigns.launched(database, quote_id)
        and (line := _line(database, quote_id, step)) is not None
    ]
    return next((each for each in found if each.room), found[0] if found else None)


def _line(database: sqlite3.Connection, quote_id: str, step: str) -> Covering | None:
    """The quote's line for `step` as it stands, or None when it has none."""
    card = cards.find_card(database, quote_id)
    lines = cast(list[JsonObject], card.payload["lines"]) if card else []
    line = next((line for line in lines if line["step"] == step), None)
    if line is None:
        return None
    tally = lookups.tallies(database, quote_id).get(step, lookups.Tally())
    used = tally.found if STEPS[step].searches else tally.looked_up
    return Covering(quote_id, step, int(line["most"]), int(line["price_each"]), used, tally.asking)


@dataclass(frozen=True)
class Asking:
    """Room claimed on a quote's line for one lookup or search page about to be asked: up to
    `most` (a lookup one person, a search page its size), counted against the line until it is
    answered (`charge`) or ends `uncharged`."""

    id: int
    quote: Covering
    most: int


def ask(database: sqlite3.Connection, quote: Covering, wanted: int, *, at: float) -> Asking | None:
    """Claim up to `wanted` of the room `quote`'s line has now (its most less what is used and
    what other lookups are asking), so lookups at once together never pass it; None when it has
    none left, or the quote has settled."""
    with transaction(database):
        line = _line(database, quote.quote_id, quote.step)
        if line is None or quote.quote_id not in atlas_balance.open_holds(database):
            return None
        most = min(wanted, line.room)
        if most <= 0:
            return None
        lookup = lookups.begin_asking(database, quote.quote_id, quote.step, asked=most, at=at)
    return Asking(lookup, line, most)


def charge(
    database: sqlite3.Connection,
    asking: Asking,
    *,
    found: int,
    records: int,
    provider: str,
    reference: str | None,
    at: float,
) -> int:
    """The lookup or search page `asking` was answered, finding `found` (a lookup one or none, a
    search each result): the records the supplier counted charged at the line's price (a miss or
    an empty search counts none, so costs nothing), and the lookup tallied, together. The amount
    charged; raises atlas_balance.NotCovered past the quote's maximum or once it has settled,
    charging nothing and leaving the lookup uncharged."""
    quote = asking.quote
    amount = records * quote.price_each
    try:
        with transaction(database):
            if amount:
                atlas_balance.charge(
                    database, quote.quote_id, amount, provider=provider, reference=reference, at=at
                )
            lookups.answered(database, asking.id, found=found, records=records, at=at)
    except atlas_balance.NotCovered:
        lookups.uncharged(database, asking.id, supplier_records=records)
        raise
    return amount


def settle_interrupted(database: sqlite3.Connection) -> None:
    """At start: every lookup the last process was still asking ends uncharged (its answer is
    lost with it, which Esoteria absorbs), so it holds none of its quote's room and the quote can
    settle."""
    lookups.settle_interrupted(database)


def uncharged(
    database: sqlite3.Connection,
    asking: Asking,
    *,
    unknown: bool = False,
    supplier_records: int | None = None,
) -> None:
    """The lookup `asking` got no answer it can be charged for (lost, or refused): it is never
    charged, and its room goes back to the line. An unknown attempt still reserves its maximum
    possible supplier records against the Profile's share, or its confirmed usage when known."""
    reserved = supplier_records if supplier_records is not None else asking.most if unknown else 0
    lookups.uncharged(database, asking.id, supplier_records=reserved)


def settle_ended(database: sqlite3.Connection, *, now: float) -> list[Card]:
    """Settle every paid quote whose task has ended (completed, or stopped or failed: the work
    stopped), whose campaign has launched (`store.stackless_campaigns.launched`: its first email
    went), or whose card never became done, once no lookup inside it is still waiting for its
    answer: charges rounded once, the rest of the hold released, and the receipt kept as the
    card's outcome. One whose card went with its deleted chat settles all the same, keeping no
    receipt. The cards that now show a receipt."""
    receipts: list[Card] = []
    for quote_id in atlas_balance.open_holds(database):
        card = cards.find_card(database, quote_id)
        if card is None:
            _settle_without_card(database, quote_id, now)
            continue
        if card.kind != "sales.quote" or lookups.still_asking(database, quote_id):
            continue
        if mailbox_orders.unsettled(database, quote_id):
            continue
        ended = _ended(database, card)
        launched = card.status == "sent" and stackless_campaigns.launched(database, quote_id)
        if card.status == "sent" and ended is None and not launched:
            continue
        stopped = ended in TASKS.group("not_done") and not launched
        settled = settle(database, card, now=now, stopped=stopped, launched=launched)
        if settled is not None:
            receipts.append(settled)
    return receipts


def settle_chat(database: sqlite3.Connection, session_id: str, *, now: float) -> None:
    """Before the chat `session_id` is deleted, its cards with it: each paid quote of it not yet
    settled settles now as Stop settles one, what was charged kept and the rest of its hold back
    to the balance; one with a lookup still asking or a mailbox order not yet known settles at a
    later look (`settle_ended`), its card gone. Its lookups and mailboxes stay the balance's."""
    for quote_id in atlas_balance.open_holds(database):
        card = cards.find_card(database, quote_id)
        if card is not None and card.session_id == session_id:
            _settle_without_card(database, quote_id, now)


def _settle_without_card(database: sqlite3.Connection, quote_id: str, now: float) -> None:
    """Settle the paid quote whose card is gone, or going, once nothing inside it is waiting."""
    if lookups.still_asking(database, quote_id) or mailbox_orders.unsettled(database, quote_id):
        return
    atlas_balance.settle(database, quote_id, at=now)


def settle(
    database: sqlite3.Connection,
    card: Card,
    *,
    now: float,
    stopped: bool = False,
    launched: bool = False,
) -> Card | None:
    """Settle the paid quote now (its task ended, or the campaign it funded `launched`): its
    charges' sum rounded once, the rest of the hold released and the receipt kept as the card's
    outcome, together; `stopped` when its work stopped before it finished (the rep's Stop, or
    the task failed), which the receipt says. The card showing its receipt; None for a card that
    isn't done (its hold released all the same). Raises atlas_balance.NotCovered for a quote
    with no open hold."""
    with transaction(database):
        released = atlas_balance.settle(database, card.id, at=now)
        receipt = _receipt(database, card, released, stopped=stopped, launched=launched)
        return cards.keep_outcome(database, card.id, receipt)


def _ended(database: sqlite3.Connection, card: Card) -> tasks.TaskStatus | None:
    """How the quote's task ended (its root's status), or None while it hasn't."""
    task = action_reviews.task_for(database, card.id)
    if task is None:
        return "completed"
    root = tasks.root(database, task)
    return root.status if tasks.terminal(root) else None


def _receipt(
    database: sqlite3.Connection,
    card: Card,
    released: atlas_balance.Entry,
    *,
    stopped: bool,
    launched: bool,
) -> JsonObject:
    """The receipt: found of quoted for each line that looks something up (a free line has
    nothing to count), its misses (a search has none: it found what it found) and charge, and
    whether the work stopped before it finished."""
    tallies = lookups.tallies(database, card.id)
    bought = mailbox_orders.bought(database, card.id)
    lines: list[dict[str, Any]] = []
    for line in card.payload["lines"]:
        step = STEPS[line["step"]]
        if step.unit is None:
            continue
        if step.checked:
            lines.append(bought.line(str(line["step"]), int(line["most"])))
            continue
        tally = tallies.get(line["step"], lookups.Tally())
        lines.append(
            {
                "step": line["step"],
                "quoted": int(line["most"]),
                "found": tally.found,
                "not_found": 0 if step.searches else tally.looked_up - tally.found,
                "charged": tally.records * int(line["price_each"]),
            }
        )
    charged = int(card.payload["set_aside"]) - released.amount
    found = ", ".join(
        f"{line['found']:,} of {line['quoted']:,} for “{STEPS[line['step']].what}”"
        for line in lines
    )
    said = (
        "The work stopped before it finished, so Atlas settled"
        if stopped
        else "The campaign launched, so Atlas settled"
        if launched
        else "Settled"
    )
    done = f"{said}: found {found}"
    if card.payload.get("renewing") and bought.ends_at is not None:
        done = f"Renewed the Atlas mailboxes until {mailbox_orders.day_of(bought.ends_at)}"
    return {
        "said": f"{done}; {dollars(charged)} charged, {dollars(released.amount)} back to the"
        " Atlas balance.",
        "receipt": {
            "lines": lines,
            "charged": charged,
            "returned": released.amount,
            "balance": atlas_balance.read(database).available,
            "stopped": stopped,
            "paused": blitz_share.stopped(database, card.id),
            "mailboxes_end_at": bought.ends_at,
        },
    }
