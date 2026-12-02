"""Paying at the checkout a purchase card (`finance.buy`) recorded, with a one-time card held in
memory, once: the step every purchase takes once the rep said yes, whoever pays (Link's one-time
card after the rep's Allow in Link, `link_purchases`; the Ramp Agent Card after Approve,
`ramp_purchases`).

The cloud computer fills the checkout and clicks its recorded pay button
(`CloudComputer.fill_and_pay`); how that went becomes how the card ends: confirmed (with what the
site said, the page's words and its picture), declined in the site's words, unknown, or take over.
The card's number never leaves the `OneTimeCard`: the outcome names its last four digits only
(docs/adr/2026-10-12-card-numbers-go-from-the-server-to-the-checkout-never-to-the-model.md).
"""

import logging
import sqlite3
from dataclasses import dataclass
from typing import Literal, cast

from atlas.approvals import purchases
from atlas.approvals.purchases import NOTHING_CHARGED
from atlas.integrations.cloud_computer import CloudComputer, CloudComputerError, NoAnswer
from atlas.integrations.cloud_computer_checkout import CheckoutResult, OneTimeCard
from atlas.integrations.cloud_computer_types import Asker
from atlas.store import purchases as purchase_store
from atlas.store.approvals import Card, JsonObject

logger = logging.getLogger(__name__)

# How much of the confirmation page's words the card keeps.
_CONFIRMATION_CHARS = 4000
NO_CLOUD_COMPUTER = (
    f"This profile has no cloud computer any more, so Atlas couldn't pay. {NOTHING_CHARGED}"
)


@dataclass(frozen=True)
class Paid:
    """How a purchase ended: its card's status, why not (`problem`) or what the site said
    (`outcome`)."""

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
    """Fill the card's checkout with `one_time` (working until `valid_until`, when the payer
    says) and click pay, once; how it ended. A confirmed checkout's picture is kept on the card.
    Never raises for the cloud computer's sake."""
    payload = card.payload
    checkout = cast(JsonObject, payload["checkout"])
    asker = Asker(card.session_id, "job", checkout.get("task_id"), checkout.get("epoch"))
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
        return Paid("failed", problem=f"Atlas couldn't pay on the site: {error} {take_over}")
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
            # The last four digits name the card that paid on its receipt (`purchases.receipt`).
            outcome: JsonObject = {"said": said, "last4": last4}
            if paid.page is not None:
                outcome["page"] = {"url": paid.page.url, "title": paid.page.title}
                outcome["confirmation"] = paid.page.snapshot[:_CONFIRMATION_CHARS]
            return Paid("sent", outcome=outcome)
        case "declined":
            problem = f"The site declined the card: {paid.detail} {NOTHING_CHARGED}"
            return Paid("failed", problem=problem)
        case "unknown":
            logger.info("a checkout ended unknown")
            return Paid("unknown", problem=purchases.unknown(payload))
        case "take_over":
            problem = f"{paid.detail} {purchases.take_over(payload, last4, valid_until)}"
            return Paid("failed", problem=problem)
