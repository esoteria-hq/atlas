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
from atlas.integrations.cloud_computer_checkout import (
    HANDED_BACK_EXPLANATIONS,
    CheckoutResult,
    HandedBackCause,
    OneTimeCard,
    classify_take_over_cause,
    handed_back_explanation,
    handed_back_message,
)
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

    @property
    def handed_back_cause(self) -> HandedBackCause | None:
        raw = self.outcome.get("handed_back_cause") if self.outcome else None
        if isinstance(raw, str) and raw in HANDED_BACK_EXPLANATIONS:
            return raw
        return None

    @property
    def handed_back_reason(self) -> str | None:
        cause = self.handed_back_cause
        return handed_back_explanation(cause) if cause is not None else None


def handed_back(
    cause: HandedBackCause,
    *,
    problem: str,
    take_over: bool = False,
) -> Paid:
    """Build a failed `Paid` carrying structured `handed_back_cause` and its plain explanation."""
    outcome: JsonObject = {
        "handed_back_cause": cause,
        "handed_back_reason": handed_back_explanation(cause),
    }
    if take_over:
        outcome["take_over"] = True
    return Paid("failed", problem=problem, outcome=outcome)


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
    if prior := purchases.unconfirmed_store_order_for_card(database, card):
        return Paid("failed", problem=purchases.double_pay_blocked(prior))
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
        cause = classify_take_over_cause(str(error))
        take_over = purchases.take_over(payload, last4, valid_until)
        return handed_back(
            cause,
            problem=f"Atlas couldn't pay on the site: {error} {take_over}",
            take_over=True,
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
            cause = paid.handed_back_cause or "other"
            lead = paid.detail or handed_back_message(cause)
            problem = f"{lead} {purchases.take_over(payload, last4, valid_until)}"
            return handed_back(cause, problem=problem, take_over=True)
