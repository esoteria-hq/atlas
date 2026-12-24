"""Following the user's Link purchases and paying for the ones they allow: the `link.purchases`
job's run, every look while a purchase card (`finance.buy`) waits.

The one-time card is fetched from Link into memory only
(docs/adr/2026-10-12-card-numbers-go-from-the-server-to-the-checkout-never-to-the-model.md).
"""

import json
import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta
from typing import Literal

import httpx

from atlas.approvals import checkouts
from atlas.approvals import purchases as purchase_rules
from atlas.approvals.purchases import NOTHING_CHARGED, UNKNOWN_PURCHASE
from atlas.config import finance_switched_on
from atlas.connections import link_spend
from atlas.connections.reach import Reach, Using, reach_by_id
from atlas.integrations.cloud_computer_checkout import HandedBackCause, handed_back_explanation
from atlas.integrations.errors import AuthorityChanged, ProviderError
from atlas.store import action_reviews, purchases
from atlas.store import approvals as cards
from atlas.store.approvals import Card, JsonObject
from atlas.store.db import transaction

logger = logging.getLogger(__name__)

type Published = Callable[[Card], None]

# Link gives the user 30 minutes to answer; Atlas stops waiting a minute after.
WAIT_FOR_THE_REP = timedelta(minutes=31)
_ENDED = {
    "denied": f"You denied it in Link. {NOTHING_CHARGED}",
    "expired": f"It expired in Link: nobody allowed it within 30 minutes. {NOTHING_CHARGED}",
    "canceled": f"It was cancelled in Link. {NOTHING_CHARGED}",
}


async def follow(using: Using, published: Published) -> dict[str, int]:
    """One run: settle the purchases a cut-off run left paying, then follow each waiting one in
    Link; `published` hears every card that changed. Returns its counts."""
    database = using.database
    counts = {"waiting": 0, "paid": 0, "ended": 0, "left_unknown": 0}
    for card in purchases.purchases(database, "sending"):
        left = cards.finish(database, card.id, "unknown", problem=UNKNOWN_PURCHASE)
        if left is not None:
            logger.warning("a purchase left paying by an earlier run is unknown")
            counts["left_unknown"] += 1
            published(left)
    for card in purchases.purchases(database, "pending"):
        outcome = await _follow(card, using, published)
        counts[outcome] += 1
    purchases.rest_while_idle(database)
    return counts


async def cancel(card: Card, using: Using) -> None:
    """Cancel the card's spend request at Link, so a late Allow pays nothing. Never raises."""
    reach = reach_by_id(using, card.connection_id) if card.connection_id else None
    if reach is not None:
        await _cancel(reach, card)


async def _follow(card: Card, using: Using, published: Published) -> str:
    database = using.database
    payload = card.payload
    try:
        action_reviews.check(database, card.id)
    except AuthorityChanged as error:
        return _ended(card, using, published, _EndDetails(str(error), cause="setting_changed"))
    reach = reach_by_id(using, card.connection_id) if card.connection_id else None
    if reach is None or not finance_switched_on("link"):
        if reach is not None:
            await _cancel(reach, card)
        why = "disconnected" if reach is None else "switched off"
        return _ended(
            card,
            using,
            published,
            _EndDetails(f"Link was {why}, so nothing was bought.", cause="setting_changed"),
        )
    late = using.clock().timestamp() > card.created_at + WAIT_FOR_THE_REP.total_seconds()
    try:
        asked = await link_spend.status(reach, str(payload["spend_request"]))
    except (ProviderError, httpx.HTTPError) as error:
        logger.warning("Link didn't say how a purchase stands: %s", type(error).__name__)
        if late:
            await _cancel(reach, card)
            return _ended(
                card, using, published, _EndDetails(_ENDED["expired"], link_status="expired")
            )
        return "waiting"
    if asked.status in link_spend.WAITING:
        if late:
            await _cancel(reach, card)
            return _ended(
                card, using, published, _EndDetails(_ENDED["expired"], link_status="expired")
            )
        if asked.status != payload.get("link_status"):
            noted = purchases.note_payload(
                database, card.id, {**payload, "link_status": asked.status}
            )
            if noted is not None:
                published(noted)
        return "waiting"
    if asked.status == "approved":
        if prior := purchase_rules.unconfirmed_store_order_for_card(database, card):
            await _cancel(reach, card)
            return _ended(
                card,
                using,
                published,
                _EndDetails(purchase_rules.double_pay_blocked(prior), link_status="canceled"),
            )
        allowed = {**payload, "link_status": "approved"}
        claimed = cards.start_sending(database, card.id, allowed, now=using.clock().timestamp())
        if claimed is None:
            return "waiting"
        published(claimed)
        return await _pay(claimed, reach, using, published)
    if asked.status in _ENDED:
        return _ended(
            card, using, published, _EndDetails(_ENDED[asked.status], link_status=asked.status)
        )
    if asked.status == "failed":
        said = f": {asked.details}" if asked.details else "."
        problem = f"Link couldn't make the card{said} {NOTHING_CHARGED}"
        return _ended(card, using, published, _EndDetails(problem, link_status="failed"))
    logger.warning("Link says a purchase Atlas didn't pay is %s", asked.status)
    settled = purchases.settle_waiting(
        database,
        card.id,
        "unknown",
        problem=UNKNOWN_PURCHASE,
        payload={**payload, "link_status": asked.status},
        now=using.clock().timestamp(),
    )
    if settled is not None:
        published(settled)
    return "ended"


async def _pay(card: Card, reach: Reach, using: Using, published: Published) -> str:
    if prior := purchase_rules.unconfirmed_store_order_for_card(using.database, card):
        await _cancel(reach, card)
        return _finished(
            card, using, published, "failed", problem=purchase_rules.double_pay_blocked(prior)
        )
    computer = using.cloud_computer
    if computer is None:
        await _cancel(reach, card)
        return _finished(
            card,
            using,
            published,
            "failed",
            problem=checkouts.NO_CLOUD_COMPUTER,
            outcome=_cause_outcome("other"),
        )
    try:
        action_reviews.check(using.database, card.id)
        handed = await link_spend.one_time_card(reach, str(card.payload["spend_request"]))
    except AuthorityChanged as error:
        return _finished(
            card,
            using,
            published,
            "failed",
            problem=str(error),
            outcome=_cause_outcome("setting_changed"),
        )
    except (ProviderError, httpx.HTTPError) as error:
        said = str(error) if isinstance(error, ProviderError) else "Link didn't answer."
        problem = f"Link didn't hand over the card: {said} {NOTHING_CHARGED}"
        return _finished(
            card,
            using,
            published,
            "failed",
            problem=problem,
            outcome=_cause_outcome("card_details"),
        )
    try:
        action_reviews.check(using.database, card.id)
        paid = await checkouts.pay(
            card,
            computer,
            handed.card,
            valid_until=handed.valid_until,
            database=using.database,
        )
    except AuthorityChanged as error:
        return _finished(
            card,
            using,
            published,
            "failed",
            problem=str(error),
            outcome=_cause_outcome("setting_changed"),
        )
    finally:
        del handed
    return _finished(
        card, using, published, paid.status, problem=paid.problem, outcome=paid.outcome
    )


def _cause_outcome(cause: HandedBackCause) -> JsonObject:
    return {
        "handed_back_cause": cause,
        "handed_back_reason": handed_back_explanation(cause),
    }


def _finished(
    card: Card,
    using: Using,
    published: Published,
    status: Literal["sent", "failed", "unknown"],
    *,
    problem: str | None = None,
    outcome: JsonObject | None = None,
) -> str:
    finished = cards.finish(using.database, card.id, status, problem=problem, outcome=outcome)
    if finished is not None:
        published(finished)
    logger.info("a purchase ended %s", status)
    return "paid" if status == "sent" else "ended"


@dataclass(frozen=True)
class _EndDetails:
    problem: str
    link_status: str = ""
    cause: HandedBackCause | None = None


def _ended(card: Card, using: Using, published: Published, end: _EndDetails) -> str:
    payload = {**card.payload, "link_status": end.link_status} if end.link_status else card.payload
    settled = purchases.settle_waiting(
        using.database,
        card.id,
        "failed",
        problem=end.problem,
        payload=payload,
        now=using.clock().timestamp(),
    )
    if settled is not None and end.cause is not None:
        with transaction(using.database):
            using.database.execute(
                "UPDATE approvals SET outcome = ? WHERE id = ? AND status = 'failed'",
                (json.dumps(_cause_outcome(end.cause)), card.id),
            )
        settled = cards.find_card(using.database, card.id) or settled
    if settled is not None:
        published(settled)
    return "ended"


async def _cancel(reach: Reach, card: Card) -> None:
    try:
        await link_spend.cancel(reach, str(card.payload["spend_request"]))
    except (ProviderError, httpx.HTTPError) as error:
        logger.warning("Link didn't cancel a spend request: %s", type(error).__name__)
