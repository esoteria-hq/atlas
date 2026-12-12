"""Paying, once, at the checkout a purchase card (`finance.buy`) recorded, with a one-time card
held in memory.

The card's number never leaves the `OneTimeCard`
(docs/adr/2026-10-12-card-numbers-go-from-the-server-to-the-checkout-never-to-the-model.md).
"""

import logging
import sqlite3
from dataclasses import dataclass
from typing import Literal, cast

from atlas.approvals import purchase_totals, purchases
from atlas.approvals.purchases import NOTHING_CHARGED
from atlas.integrations.cloud_computer import CloudComputer, CloudComputerError, NoAnswer
from atlas.integrations.cloud_computer_checkout import CheckoutResult, OneTimeCard
from atlas.integrations.cloud_computer_types import Asker
from atlas.store import action_reviews
from atlas.store import purchases as purchase_store
from atlas.store.approvals import Card, JsonObject

logger = logging.getLogger(__name__)

_CONFIRMATION_CHARS = 4000
NO_CLOUD_COMPUTER = (
    f"This profile has no cloud computer any more, so Atlas couldn't pay. {NOTHING_CHARGED}"
)


@dataclass(frozen=True)
class Paid:
    status: Literal["sent", "failed", "unknown"]
    problem: str | None = None
    outcome: JsonObject | None = None


async def pay(
    card: Card,
    computer: CloudComputer,
    one_time: OneTimeCard,
    *,
    valid_until: str,
    database: sqlite3.Connection,
) -> Paid:
    """Fill the card's checkout with `one_time` and click pay, once. Never raises for the cloud
    computer's sake."""
    payload = card.payload
    checkout = cast(JsonObject, payload["checkout"])
    task_id = checkout.get("task_id")
    proposing = action_reviews.task_for(database, card.id)
    borrowed = bool(checkout.get("browser_only")) or (
        proposing is not None and task_id is not None and task_id != proposing.id
    )
    asker = Asker(card.session_id, "job", task_id, checkout.get("epoch"), browser_only=borrowed)
    last4 = one_time.last4
    try:
        paid = await computer.fill_and_pay(
            one_time,
            pay_button=int(checkout["pay_button"]),
            evidence=str(checkout["evidence"]),
            asker=asker,
        )
    except NoAnswer:
        logger.warning("a checkout's fill and pay got no answer")
        return Paid("unknown", problem=purchases.unknown(payload))
    except CloudComputerError as error:
        take_over = purchases.take_over(payload, last4, valid_until)
        return Paid(
            "failed",
            problem=f"Atlas couldn't pay on the site: {error} {take_over}",
            outcome={"take_over": True},
        )
    return _settled(card, database, paid, last4=last4, valid_until=valid_until)


def _settled(
    card: Card, database: sqlite3.Connection, paid: CheckoutResult, *, last4: str, valid_until: str
) -> Paid:
    payload = card.payload
    match paid.outcome:
        case "confirmed":
            if paid.picture:
                purchase_store.keep_picture(database, card.id, paid.picture)
            amount = cast(JsonObject, payload["amount"])
            said = (
                f"Paid {amount['display']} at {payload['merchant']} with"
                f" {purchases.paid_with(payload, last4)}: {paid.detail}"
            )
            outcome: JsonObject = {"said": said, "last4": last4}
            if paid.page is not None:
                outcome["page"] = {"url": paid.page.url, "title": paid.page.title}
                outcome["confirmation"] = paid.page.snapshot[:_CONFIRMATION_CHARS]
                found = purchase_totals.mismatch(amount, paid.page.snapshot, title=paid.page.title)
                if found is not None:
                    charged, warning = found
                    outcome["charged_amount"] = charged
                    outcome["total_mismatch"] = True
                    outcome["said"] = f"{said} {warning}"
            return Paid("sent", outcome=outcome)
        case "declined":
            problem = f"The site declined the card: {paid.detail} {NOTHING_CHARGED}"
            return Paid("failed", problem=problem)
        case "unknown":
            logger.info("a checkout ended unknown")
            return Paid("unknown", problem=purchases.unknown(payload))
        case "take_over":
            problem = f"{paid.detail} {purchases.take_over(payload, last4, valid_until)}"
            return Paid("failed", problem=problem, outcome={"take_over": True})
