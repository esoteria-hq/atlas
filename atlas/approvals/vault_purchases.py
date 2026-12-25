"""Paying at checkout with a Vault-sealed payment card or Shop Pay card.

The sealed card is opened into an ephemeral `OneTimeCard` in memory for the single checkout fill
and deleted immediately after (`finally`).
"""

import sqlite3
from typing import cast

from atlas.approvals import checkouts, purchase_totals, purchases
from atlas.approvals.checkouts import Paid
from atlas.connections.reach import Using
from atlas.integrations.cloud_computer import CloudComputerError, NoAnswer
from atlas.integrations.cloud_computer_checkout import (
    BillingAddress,
    HandedBackCause,
    OneTimeCard,
    handed_back_explanation,
)
from atlas.integrations.cloud_computer_types import Asker, Page
from atlas.integrations.errors import AuthorityChanged
from atlas.store import action_reviews, vault
from atlas.store.approvals import Card, JsonObject
from atlas.vault_entries import PaymentCardDetails


async def execute(card: Card, using: Using, database: sqlite3.Connection) -> Paid:
    """Validate double-pay guard, 24h TTL, accepted brands, and live checkout page, then pay."""
    if prior := purchases.unconfirmed_store_order_for_card(database, card):
        return Paid("failed", problem=purchases.double_pay_blocked(prior))
    now = using.clock().timestamp()
    saved_card, problem, cause = await _verified_checkout_card(card, using, database, now)
    if problem is not None or saved_card is None:
        return checkouts.handed_back(cause or "other", problem=problem or purchases.NOTHING_CHARGED)
    one_time: OneTimeCard | None = None
    try:
        action_reviews.check(database, card.id, now=now)
        one_time = _one_time_card(saved_card)
        computer = using.cloud_computer
        assert computer is not None
        return await checkouts.pay(card, computer, one_time, valid_until="", database=database)
    except AuthorityChanged as error:
        explanation = handed_back_explanation("setting_changed")
        return checkouts.handed_back(
            "setting_changed",
            problem=f"{error}: {explanation}. {purchases.NOTHING_CHARGED}",
        )
    finally:
        del one_time
        del saved_card


async def _verified_checkout_card(
    card: Card, using: Using, database: sqlite3.Connection, now: float
) -> tuple[PaymentCardDetails | None, str | None, HandedBackCause | None]:
    precheck = _precheck_failure(card, database, now)
    if precheck is not None:
        return None, precheck[0], precheck[1]
    computer = using.cloud_computer
    if computer is None:
        return None, checkouts.NO_CLOUD_COMPUTER, "other"
    saved_card, problem = _open_saved_card(database, card.payload)
    if problem is not None or saved_card is None:
        return None, problem, "card_details"
    if brand_problem := _brand_refusal(card.payload, saved_card):
        return None, brand_problem, "card_details"
    live_check = await _live_checkout_problem(computer, card, database)
    if live_check is not None:
        return None, live_check[0], live_check[1]
    return saved_card, None, None


async def _live_checkout_problem(
    computer: object, card: Card, database: sqlite3.Connection
) -> tuple[str, HandedBackCause] | None:
    from atlas.integrations.cloud_computer import CloudComputer

    assert isinstance(computer, CloudComputer)
    try:
        page = await computer.snapshot(_checkout_asker(card, database))
    except (NoAnswer, CloudComputerError) as error:
        explanation = handed_back_explanation("checkout_total")
        return (
            f"Atlas couldn't verify the live checkout total before paying ({explanation}): "
            f"{error} {purchases.NOTHING_CHARGED}",
            "checkout_total",
        )
    return _page_check_refusal(card.payload, page)


def _precheck_failure(
    card: Card, database: sqlite3.Connection, now: float
) -> tuple[str, HandedBackCause] | None:
    try:
        action_reviews.check(database, card.id, now=now)
    except AuthorityChanged as error:
        explanation = handed_back_explanation("setting_changed")
        return f"{error}: {explanation}. {purchases.NOTHING_CHARGED}", "setting_changed"
    try:
        purchases.check_not_expired(card, now)
    except purchases.PurchaseExpired as error:
        return f"{error} {purchases.NOTHING_CHARGED}", "other"
    return None


def _open_saved_card(
    database: sqlite3.Connection, payload: JsonObject
) -> tuple[PaymentCardDetails | None, str | None]:
    explanation = handed_back_explanation("card_details")
    entry_id = str(cast(JsonObject, payload.get("card") or {}).get("id") or "")
    if not entry_id:
        return (
            None,
            f"No saved Vault card was chosen for this checkout: {explanation}. "
            f"{purchases.NOTHING_CHARGED}",
        )
    try:
        return vault.payment_card(database, entry_id), None
    except vault.EntryUnreadable:
        return (
            None,
            f"That Vault card could not be opened: {explanation}. {purchases.NOTHING_CHARGED}",
        )
    except vault.NoSuchEntry:
        return (
            None,
            f"That Vault card is no longer in your Vault: {explanation}. "
            f"{purchases.NOTHING_CHARGED}",
        )
    except vault.VaultUnavailable as error:
        return None, f"{error}: {explanation}. {purchases.NOTHING_CHARGED}"


def _brand_refusal(payload: JsonObject, saved_card: PaymentCardDetails) -> str | None:
    raw = cast(list[object], payload.get("accepted_brands") or [])
    accepted = [str(each).strip() for each in raw if str(each).strip()]
    if not accepted:
        return None
    if saved_card.brand.casefold() in {brand.casefold() for brand in accepted}:
        return None
    merchant = str(payload.get("merchant") or "this merchant")
    listed = ", ".join(accepted)
    explanation = handed_back_explanation("card_details")
    return (
        f"{saved_card.brand} is not accepted by {merchant} (accepts {listed}): {explanation}. "
        f"{purchases.NOTHING_CHARGED}"
    )


def _page_check_refusal(payload: JsonObject, page: Page) -> tuple[str, HandedBackCause] | None:
    failure = purchase_totals.verify_checkout_page(
        payload, page_url=page.url, snapshot=page.snapshot, title=page.title
    )
    if failure is None:
        return None
    return failure.problem(suffix=purchases.NOTHING_CHARGED), failure.cause


def _one_time_card(saved_card: PaymentCardDetails) -> OneTimeCard:
    billing = (
        BillingAddress(
            line1="",
            city="",
            postal_code=saved_card.billing_postal_code,
            country=saved_card.billing_country,
        )
        if (saved_card.billing_postal_code or saved_card.billing_country)
        else None
    )
    return OneTimeCard(
        number=saved_card.number.get_secret_value(),
        expiry_month=saved_card.expiry_month,
        expiry_year=saved_card.expiry_year,
        cvc=saved_card.cvc.get_secret_value(),
        name=saved_card.cardholder_name,
        billing_address=billing,
    )


def _checkout_asker(card: Card, database: sqlite3.Connection) -> Asker:
    checkout = cast(JsonObject, card.payload["checkout"])
    task_id = checkout.get("task_id")
    proposing = action_reviews.task_for(database, card.id)
    borrowed = bool(checkout.get("browser_only")) or (
        proposing is not None and task_id is not None and task_id != proposing.id
    )
    return Asker(card.session_id, "job", task_id, checkout.get("epoch"), browser_only=borrowed)
