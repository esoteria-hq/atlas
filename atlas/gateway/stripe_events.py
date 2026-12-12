"""`POST /stripe/events`: Stripe telling the gateway a Plan was paid, renewed, failed to renew or
ended. The gateway's own; it reaches no profile
(docs/adr/2026-10-17-the-gateway-checks-plans-and-a-builder-makes-profiles.md).

The raw body's signature is checked against `BILLING_STRIPE_WEBHOOK_SECRET` (503 when unset, so
Stripe keeps it). Each event is handled once; its subscription is read again from Stripe, so events
arriving out of order or twice leave the Plan as Stripe has it now. A subscription is the Own-key
plan where it paid `own_key_price` when the gateway first heard of it, and the full Plan
otherwise; it keeps that however the settings' Prices change later. A Plan that is good and has no
profile yet gets its build queued, or a place on the waiting list. A second subscription still
charging beside a good Plan (the Account paid twice) is cancelled at once, logged as a warning and
told in the Accounts Slack channel for someone to refund; the Plan stays the first.
"""

import logging
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, cast

from starlette.datastructures import Headers
from starlette.responses import JSONResponse
from starlette.types import Receive, Scope, Send

from atlas.bearer import RunsOn
from atlas.gateway import callback_body, settings
from atlas.gateway.accounts import Accounts
from atlas.gateway.plans import PaidPlan, Plan, good, paid_over
from atlas.gateway.slack_alerts import Alert, log_only
from atlas.gateway.stripe import (
    Stripe,
    StripeError,
    Subscription,
    subscription_of,
    verified_event,
)

PATH = "/stripe/events"
# Stripe's subscription statuses that charge.
_PAID_UP = frozenset({"active", "trialing"})

log = logging.getLogger("atlas.gateway")


@dataclass(frozen=True)
class Billing:
    """Esoteria's Stripe as the gateway holds it; `stripe` None where paying isn't set up."""

    stripe: Stripe | None
    webhook_secret: str | None
    settings: Callable[[], settings.Settings]
    alert: Alert = log_only


def handles(scope: Scope) -> bool:
    return scope["type"] == "http" and scope["method"] == "POST" and scope["path"] == PATH


@dataclass(frozen=True)
class StripeDelivery:
    """Collaborators `deliver` needs to verify and apply one Stripe webhook event."""

    accounts: Accounts
    billing: Billing
    now: Callable[[], float]
    plan_moved: Callable[[str], None]


async def deliver(
    scope: Scope,
    receive: Receive,
    send: Send,
    delivery: StripeDelivery,
) -> int:
    """`delivery.plan_moved` is told each Account whose Plan an event moved to the other model key,
    so its open sockets close and the next one carries the Plan (`credentials.on_behalf`)."""
    accounts, billing, now, plan_moved = (
        delivery.accounts,
        delivery.billing,
        delivery.now,
        delivery.plan_moved,
    )
    raw = await callback_body.read(scope, receive, send)
    if isinstance(raw, int):
        return raw
    if billing.stripe is None or not billing.webhook_secret:
        return await _answer(scope, receive, send, 503, "Payments aren't set up here.")
    header = Headers(scope=scope).get("stripe-signature", "")
    event = verified_event(raw, header, billing.webhook_secret, now())
    if event is None:
        return await _answer(scope, receive, send, 400, "That isn't an event Stripe signed.")
    event_id = str(event.get("id", ""))
    if not event_id or accounts.plans.handled(event_id):
        return await _answer(scope, receive, send, 200, "Already handled.")
    try:
        await _apply(event, accounts, billing, now, plan_moved)
    except StripeError as failed:
        # Unhandled: Stripe sends it again.
        log.warning("Stripe event %s couldn't be handled: %s", event_id, failed)
        return await _answer(scope, receive, send, 503, "Stripe couldn't be read; send it again.")
    accounts.plans.mark_handled(event_id)
    return await _answer(scope, receive, send, 200, "Handled.")


async def _apply(
    event: dict[str, Any],
    accounts: Accounts,
    billing: Billing,
    now: Callable[[], float],
    plan_moved: Callable[[str], None],
) -> None:
    assert billing.stripe is not None
    subscription_id = subscription_of(event)
    if subscription_id is None:
        return
    subscription = await billing.stripe.subscription(subscription_id)
    known = accounts.plans.for_subscription(subscription.id)
    found = cast(dict[str, Any], cast(dict[str, Any], event.get("data", {})).get("object", {}))
    account_id = (
        subscription.account
        or (known.account if known else None)
        or (found.get("client_reference_id") if found.get("object") == "checkout.session" else None)
    )
    account = accounts.account(account_id) if isinstance(account_id, str) else None
    if account is None:
        log.warning("Stripe subscription %s names no Account here", subscription.id)
        return
    before = accounts.plans.of(account.id)
    if _superseded(before, subscription.id, subscription.status, now()):
        if subscription.status in _PAID_UP:
            # A second subscription beside a good Plan (paid twice, from the app and the site)
            # would charge every month unseen: Billing and deleting the Account know only the
            # Plan's. Read again from Stripe, a cancelled one isn't paid up, so a replay is a no-op.
            await billing.stripe.cancel(subscription.id)
            told = (
                f"Stripe subscription {subscription.id} (customer {subscription.customer}) was a"
                f" second one beside Account {account.id}'s Plan. Atlas cancelled it; refund its"
                " first payment in Stripe."
            )
            log.warning(told)
            await billing.alert(told)
            return
        log.info("Stripe subscription %s is no longer %s's Plan", subscription.id, account.id)
        return
    same = before is not None and before.subscription == subscription.id
    failed_at = None
    if subscription.status == "past_due":
        # When the renewal first failed: the grace runs from then, however many events follow.
        kept = before.payment_failed_at if same and before is not None else None
        failed_at = kept if kept is not None else now()
    # A Plan refunded because its Atlas couldn't be built stays so, whatever Stripe says next.
    refunded = same and before is not None and before.status == "refunded"
    plan = accounts.plans.set_paid(
        account.id,
        PaidPlan(
            customer=subscription.customer,
            subscription=subscription.id,
            status="refunded" if refunded else subscription.status,
            until=subscription.until,
            payment_failed_at=failed_at,
            # A subscription keeps the key it started on, whatever Price the settings name later.
            runs_on=before.runs_on
            if same and before is not None
            else _runs_on(subscription, billing.settings()),
            renews=subscription.renews,
        ),
    )
    if before is not None and before.runs_on != plan.runs_on:
        plan_moved(account.id)
    if good(plan, now()) and account.profile is None:
        accounts.jobs.build_or_wait(account.id, billing.settings().most_reps, paid=True)


def _runs_on(subscription: Subscription, now_set: settings.Settings) -> RunsOn:
    return "own-key" if now_set.own_key_price in subscription.prices else "atlas-key"


def _superseded(before: Plan | None, subscription: str, status: str, now: float) -> bool:
    """Whether an event of `subscription` is about one the Account has moved on from: its Plan is
    another subscription (or a Free plan) that's still good, or the event's isn't paid up, so it
    would only undo a newer one (Stripe retrying an old invoice, a late cancellation). A paid-up
    subscription takes the place of a Free plan that ends (`paid_over`: an invited guest paying
    during their Free week), on the key it runs on."""
    if before is None or before.subscription == subscription:
        return False
    return status not in _PAID_UP or (good(before, now) and not paid_over(before))


async def _answer(scope: Scope, receive: Receive, send: Send, status: int, said: str) -> int:
    await JSONResponse({"said": said}, status_code=status)(scope, receive, send)
    return status
