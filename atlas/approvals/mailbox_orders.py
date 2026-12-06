"""Buying a paid Sales quote's Atlas mailboxes, exactly once."""

import calendar
import logging
import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime

import httpx

from atlas.connections.reach import Reach, Using, atlas_supplied
from atlas.integrations import instantly_orders
from atlas.integrations.errors import ProviderError, may_have_done
from atlas.integrations.instantly_orders import Mailbox, Order
from atlas.store import approvals as cards
from atlas.store import atlas_balance, atlas_mailbox_renewals, atlas_mailboxes
from atlas.store.approvals import Card, JsonObject
from atlas.store.atlas_mailbox_renewals import Renewal
from atlas.store.atlas_mailboxes import AtlasMailbox
from atlas.store.connections import atlas_supplied as atlas_supplied_connection
from atlas.store.db import transaction
from atlas.store.users_name import users_name

logger = logging.getLogger(__name__)

# Seconds after an answer was lost before Atlas looks for the order among the supplier's.
LOOK_AGAIN_AFTER = 60.0
MOST_ASKS = 2
ABSENT_LOOKS = 3
LOOK_SLOWLY_AFTER = 15 * 60.0
LOOKED_FOR = 24 * 3600.0
# Seconds after an order is placed, and then between looks, that its mailboxes' readiness is looked
# at.
READY_LOOK_AFTER = 60.0
_LOST = (
    " The mailbox order's answer was lost, so Atlas is checking whether it went through before it"
    " asks again (it never buys twice); the money stays set aside meanwhile."
)
_STILL_LOOKING = (
    " Atlas still can't tell whether the mailbox order went through, so it keeps checking for a"
    " day before it gives up on it; the money stays set aside meanwhile."
)


@dataclass(frozen=True)
class Bought:
    order: atlas_mailboxes.Order | None
    mailboxes: list[AtlasMailbox]
    renewal: Renewal | None = None

    def line(self, step: str, quoted: int) -> JsonObject:
        renewal = self.renewal
        if step == "mailboxes":
            found = renewal.mailboxes if renewal else len(self.mailboxes)
            charged = (
                renewal.mailboxes_charged
                if renewal
                else self.order.mailboxes_charged
                if self.order
                else None
            )
        else:
            found = renewal.domains if renewal else len({m.domain for m in self.mailboxes})
            charged = (
                renewal.domains_charged
                if renewal
                else self.order.domains_charged
                if self.order
                else None
            )
        return {
            "step": step,
            "quoted": quoted,
            "found": found,
            "not_found": 0,
            "charged": charged or 0,
        }

    @property
    def ends_at(self) -> float | None:
        if self.renewal:
            return self.renewal.ends_at
        return max((mailbox.ends_at for mailbox in self.mailboxes), default=None)


def bought(database: sqlite3.Connection, quote_id: str) -> Bought:
    if renewal := atlas_mailbox_renewals.renewal(database, quote_id):
        return Bought(None, [], renewal)
    made = atlas_mailboxes.order_of(database, quote_id)
    return Bought(made, atlas_mailboxes.mailboxes(database, made.id) if made else [])


def unsettled(database: sqlite3.Connection, quote_id: str) -> bool:
    return atlas_mailboxes.unsettled(database, quote_id)


def settle_interrupted(database: sqlite3.Connection) -> None:
    """At start: an order the last process was still asking, or never began for a quote it paid,
    is unknown and looked for at once, so it is ordered only once proven absent."""
    atlas_mailboxes.settle_interrupted(database, look_at=0.0)
    workspace = atlas_supplied_connection(database, instantly_orders.PROVIDER)
    for quote_id in atlas_balance.open_holds(database):
        card = cards.find_card(database, quote_id)
        part = card.payload.get("mailboxes") if card and card.status == "sent" else None
        if card is None or not part or card.payload.get("renewing"):
            continue
        atlas_mailboxes.recovered(
            database,
            card.id,
            connection_id=workspace.id if workspace else "",
            domains=[str(domain) for domain in part["domains"]],
            months=int(part["months"]),
            lines=list(card.payload["lines"]),
            at=card.decided_at or card.created_at,
        )


async def order(card: Card, using: Using) -> Card:
    """Order the paid (`sent`) quote's Atlas mailboxes, once; the card as it then stands. A card
    that isn't paid, buys none or ordered already is left as it is."""
    part = card.payload.get("mailboxes")
    if card.status != "sent" or not part:
        return card
    database, now = using.database, using.clock().timestamp()
    reach = atlas_supplied(using)
    made = atlas_mailboxes.begin(
        database,
        card.id,
        connection_id=reach.connection.id if reach else "",
        domains=[str(domain) for domain in part["domains"]],
        months=int(part["months"]),
        lines=list(card.payload["lines"]),
        at=now,
    )
    if made is None:
        return card
    if reach is None:
        return told(database, card, _failed(database, made, "they aren't switched on any more"))
    try:
        words = await _ask(using, reach, made, now)
    except Exception:
        # Whatever went wrong, the supplier may have placed the order.
        logger.exception("ordering Atlas mailboxes for quote %s failed", card.id)
        words = _lost(using, made, now)
    return told(database, card, words)


async def look_again(using: Using) -> None:
    """Look for each unknown order due now among the supplier's orders: found, it was placed;
    proven absent, it is asked again once, else it failed."""
    database, now = using.database, using.clock().timestamp()
    for made in atlas_mailboxes.due(database, now):
        reach = atlas_supplied(using)
        if reach is None:
            _later(using, made, now)
            continue
        try:
            words = await _looked_for(using, reach, made, now)
        except (ProviderError, httpx.HTTPError) as error:
            logger.warning("couldn't look for Atlas mailbox order %s: %s", made.id, error)
            _later(using, made, now)
            continue
        except Exception:
            logger.exception("looking for Atlas mailbox order %s failed", made.id)
            _later(using, made, now)
            continue
        if words and (card := cards.find_card(database, made.quote_id)):
            told(database, card, words)


async def _looked_for(
    using: Using, reach: Reach, made: atlas_mailboxes.Order, now: float
) -> str | None:
    listed = await reach.call(lambda key: instantly_orders.orders(reach.http, key))
    ours = {placed.domain for placed in listed if not placed.cancelled}
    present = [domain for domain in made.domains if domain in ours]
    if present:
        every = await reach.call(lambda key: instantly_orders.ordered_mailboxes(reach.http, key))
        found = [mailbox for mailbox in every if mailbox.domain in present]
        if not found:
            _later(using, made, now)
            return None
        return await _placed(using, reach, made, found, None)
    looks = atlas_mailboxes.absent(using.database, made.id, look_at=now + LOOK_AGAIN_AFTER)
    if looks < ABSENT_LOOKS:
        return None
    if made.attempts < MOST_ASKS:
        again = atlas_mailboxes.ask_again(using.database, made.id)
        return await _ask(using, reach, again, now) if again else None
    if now < made.asked_at + LOOKED_FOR:
        # The supplier's list can lag: an order not listed yet may still have been placed.
        atlas_mailboxes.unknown(using.database, made.id, look_at=now + LOOK_SLOWLY_AFTER)
        return _STILL_LOOKING if looks == ABSENT_LOOKS else None
    return _failed(using.database, made, "the order never went through")


async def _ask(using: Using, reach: Reach, made: atlas_mailboxes.Order, now: float) -> str:
    try:
        answer = await reach.call(lambda key: instantly_orders.place(reach.http, key, made.domains))
    except ProviderError as error:
        if may_have_done(error):
            return _lost(using, made, now)
        logger.warning("Atlas mailbox order %s was refused: %s", made.id, error)
        return _refused(using, made, now, "the order was refused")
    except httpx.HTTPError:
        return _lost(using, made, now)
    if not answer.placed:
        return _refused(using, made, now, "they were no longer for sale")
    return await _placed(using, reach, made, list(answer.mailboxes), answer)


def _refused(using: Using, made: atlas_mailboxes.Order, now: float, why: str) -> str:
    """Refusing a second ask may be the first ask's doing: its domains sold, not yet listed."""
    if made.attempts > 1:
        logger.warning("Atlas mailbox order %s was refused again; looking for it", made.id)
        _later(using, made, now)
        return ""
    return _failed(using.database, made, why)


async def _placed(
    using: Using,
    reach: Reach,
    made: atlas_mailboxes.Order,
    mailboxes: list[Mailbox],
    answer: Order | None,
) -> str:
    database, now = using.database, using.clock().timestamp()
    lines = {str(line["step"]): line for line in _lines_of(database, made)}
    domains = [domain for domain in made.domains if any(m.domain == domain for m in mailboxes)]
    # Instantly lists an order with no price, so one found later is charged at its quote's check.
    mailbox_cost = _cost(
        lines.get("mailboxes"), len(mailboxes), answer.mailbox_month if answer else None
    )
    domain_cost = _cost(lines.get("domains"), len(domains), answer.domain_year if answer else None)
    ends_at = months_on(made.asked_at, made.months)
    bought_now = [(mailbox.address, mailbox.domain) for mailbox in mailboxes]
    reference = ", ".join(domains)

    def recorded(mailboxes_charged: int, domains_charged: int) -> bool:
        return atlas_mailboxes.placed(
            database,
            made.id,
            bought_now,
            ends_at=ends_at,
            mailboxes_charged=mailboxes_charged,
            domains_charged=domains_charged,
            look_at=now + READY_LOOK_AFTER,
        )

    try:
        with transaction(database):
            placed_now = recorded(mailbox_cost, domain_cost)
            for amount in (mailbox_cost, domain_cost) if placed_now else ():
                if amount:
                    atlas_balance.charge(
                        database,
                        made.quote_id,
                        amount,
                        provider=instantly_orders.PROVIDER,
                        reference=reference,
                        at=now,
                    )
    except atlas_balance.NotCovered:
        logger.warning("Atlas mailbox order %s was bought past its quote's hold", made.id)
        placed_now = recorded(0, 0)
    if not placed_now:
        return ""
    await name_for_rep(using, reach, mailboxes)
    return _bought(len(mailboxes), len(domains), ends_at)


def _bought(mailboxes: int, domains: int, ends_at: float) -> str:
    return (
        f" Atlas bought {mailboxes:,} Atlas mailboxes on {domains:,} domains, theirs until"
        f" {day_of(ends_at)}; they are getting ready to send."
    )


async def name_for_rep(using: Using, reach: Reach, mailboxes: list[Mailbox]) -> None:
    """Name each mailbox's sending account for the user; one not listed yet, or whose naming fails,
    keeps its name until a readiness look names it. Never raises."""
    name = users_name(using.database)
    if name is None:
        return
    first, _, last = name.partition(" ")
    for mailbox in mailboxes:
        try:
            await reach.call(
                lambda key, address=mailbox.address: instantly_orders.name_account(
                    reach.http, key, address, first, last
                )
            )
        except (ProviderError, httpx.HTTPError) as error:
            logger.info("couldn't name an Atlas mailbox for the rep yet: %s", error)
            continue
        except Exception:
            logger.exception("naming Atlas mailbox %s for the rep failed", mailbox.address)
            continue
        atlas_mailboxes.named(using.database, mailbox.address)


def _lines_of(database: sqlite3.Connection, made: atlas_mailboxes.Order) -> list[JsonObject]:
    if made.lines is not None:
        return made.lines
    card = cards.find_card(database, made.quote_id)
    return list(card.payload["lines"]) if card else []


def _cost(line: JsonObject | None, count: int, supplier_each: int | None) -> int:
    if line is None:
        return 0
    markup = int(line["price_each"]) - int(line["supplier_cost_each"])
    each = int(line["price_each"]) if supplier_each is None else max(supplier_each + markup, 0)
    return min(count * each * int(line["periods"]), int(line["most_cost"]))


def months_on(at: float, months: int) -> float:
    """`months` calendar months after `at`; a 31st into a shorter month lands on its last day."""
    start = datetime.fromtimestamp(at, UTC)
    year, month = divmod(start.month - 1 + months, 12)
    day = min(start.day, calendar.monthrange(start.year + year, month + 1)[1])
    return start.replace(year=start.year + year, month=month + 1, day=day).timestamp()


def day_of(at: float) -> str:
    moment = datetime.fromtimestamp(at, UTC)
    return f"{moment:%B} {moment.day}, {moment.year}"


def _lost(using: Using, made: atlas_mailboxes.Order, now: float) -> str:
    if _later(using, made, now):
        return _LOST
    standing = atlas_mailboxes.find_order(using.database, made.id)
    if standing is None or standing.state != "placed":
        return ""
    bought = atlas_mailboxes.mailboxes(using.database, made.id)
    ends_at = max((mailbox.ends_at for mailbox in bought), default=standing.asked_at)
    return _bought(len(bought), len({mailbox.domain for mailbox in bought}), ends_at)


def _later(using: Using, made: atlas_mailboxes.Order, now: float) -> bool:
    return atlas_mailboxes.unknown(using.database, made.id, look_at=now + LOOK_AGAIN_AFTER)


def _failed(database: sqlite3.Connection, made: atlas_mailboxes.Order, why: str) -> str:
    problem = f"Atlas couldn't buy the mailboxes: {why}. Nothing was charged for them."
    atlas_mailboxes.failed(database, made.id, problem)
    return (
        f" {problem} What was set aside for them goes back to the balance when the quote settles."
    )


def told(database: sqlite3.Connection, card: Card, words: str) -> Card:
    outcome = card.outcome or {}
    said = f"{outcome.get('said', '')}{words}"
    return cards.keep_outcome(database, card.id, {**outcome, "said": said}) or card
