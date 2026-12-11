"""What the window shows of paying, read from Esoteria's Stripe: each Plan's price (the full Plan's
and the Own-key plan's, each read again every ten minutes) for Start your Atlas and the Plan's
page, and Settings' Billing tab: the card, the newest invoices, cancelling the Plan at its period's
end or keeping it, and Stripe's customer portal opened at one step."""

import asyncio
import logging
import time
from collections.abc import Callable
from typing import Literal

from atlas.bearer import RunsOn
from atlas.gateway.plans import PaidPlan, Plan, Plans
from atlas.gateway.stripe import Card, Price, StripeError
from atlas.gateway.stripe_events import Billing

# How long the price read from Stripe is shown before it's read again; how long a Plan read
# waits on Stripe for it; how long after Stripe failed it is asked again.
PRICE_FOR = 600.0
PRICE_WAIT = 2.0
RETRY_AFTER = 60.0
# How many invoices the Billing tab lists: a year's, monthly.
INVOICES_SHOWN = 12
# Where Stripe's portal comes back to: the website opens Settings' Billing tab.
BACK = "/#billing"

# The steps of Stripe's portal the Billing tab opens (`atlas/api/contracts/billing.py`'s
# BillingStep; the gateway may not import it).
type Step = Literal["card", "invoices", "cancel", "renew"]
STEPS: tuple[Step, ...] = ("card", "invoices", "cancel", "renew")
# Why a user cancelled, as Stripe's cancellation feedback names it (`BillingCancelReason`).
REASONS = frozenset(
    {
        "too_expensive",
        "unused",
        "missing_features",
        "switched_service",
        "too_complex",
        "low_quality",
        "customer_service",
        "other",
    }
)

log = logging.getLogger("atlas.gateway")


class ShownPrice:
    """The price of the Plan that runs on `runs_on` as Start your Atlas and the Plan's page show
    it, read from Stripe and kept for `PRICE_FOR` seconds; one per Plan per gateway, shared by every
    page that shows it. A read never holds
    a Plan up: one Stripe read at a time, waited on for at most `wait` seconds, and after a failure
    Stripe isn't asked again for `RETRY_AFTER` seconds (the last price read, if any, meanwhile)."""

    def __init__(
        self,
        billing: Billing,
        runs_on: RunsOn = "atlas-key",
        # real clock: the gateway's own clock, a default a test replaces
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._billing = billing
        self._runs_on: RunsOn = runs_on
        self._clock = clock
        self._price: tuple[float, Price] | None = None
        self._failed_at: float | None = None
        self._reading: asyncio.Task[Price | None] | None = None

    async def __call__(self, wait: float = PRICE_WAIT) -> str | None:
        """The Plan's price, "$259 a month"; None where paying for it isn't set up or Stripe
        hasn't answered."""
        kept = self._price[1].shown() if self._price else None
        now = self._clock()
        if self._price and now - self._price[0] <= PRICE_FOR:
            return kept
        if self._failed_at is not None and now - self._failed_at <= RETRY_AFTER:
            return kept
        if self._reading is None or self._reading.done():
            self._reading = asyncio.create_task(self._read())
        try:
            read = await asyncio.wait_for(asyncio.shield(self._reading), wait)
        except TimeoutError:
            return kept
        return read.shown() if read else kept

    async def _read(self) -> Price | None:
        stripe, price = self._billing.stripe, self._billing.settings().price_of(self._runs_on)
        if stripe is None or price is None:
            return None
        try:
            read = await stripe.price(price)
        except StripeError as unread:
            log.warning("Stripe's price %s couldn't be read: %s", price, unread)
            self._failed_at = self._clock()
            return None
        self._price, self._failed_at = (self._clock(), read), None
        return read


def can_pay(billing: Billing) -> bool:
    """Whether Esoteria takes payment on this server: Stripe and a Plan's price set up."""
    return billing.stripe is not None and billing.settings().price is not None


async def view(billing: Billing, plan: Plan | None) -> dict[str, object]:
    """The Billing tab's read (`atlas/api/contracts/billing.py`'s BillingView) for `plan`: the
    card and newest invoices Stripe holds for a paid Plan; nothing at Stripe for a Free plan."""
    stripe = billing.stripe
    box = billing.settings().publishable_key is not None
    if stripe is None or not _paid_through_stripe(plan):
        return _view(None, [], can_manage=False, answered=True, card_box=False)
    assert plan is not None and plan.customer is not None
    try:
        card = await stripe.card(plan.subscription) if plan.subscription else None
        invoices = await stripe.invoices(plan.customer, INVOICES_SHOWN)
    except StripeError as unread:
        log.warning("Stripe's billing for %s couldn't be read: %s", plan.account, unread)
        return _view(None, [], can_manage=True, answered=False, card_box=box)
    shown: list[dict[str, object]] = [
        {"id": i.id, "at": i.at, "amount": i.shown(), "paid": i.paid, "url": i.url}
        for i in invoices
    ]
    return _view(card, shown, can_manage=True, answered=True, card_box=box)


def _view(
    card: Card | None,
    invoices: list[dict[str, object]],
    *,
    can_manage: bool,
    answered: bool,
    card_box: bool,
) -> dict[str, object]:
    return {
        "card": {"brand": card.brand, "last4": card.last4} if card else None,
        "invoices": invoices,
        "can_manage": can_manage,
        "answered": answered,
        "card_box": card_box,
    }


async def portal(billing: Billing, plan: Plan | None, to: Step, public_url: str) -> str | None:
    """Stripe's customer portal for `plan`, at the step `to` names (its home for "invoices" and
    "renew", where a cancelled Plan is renewed), coming back by itself to the website's Billing
    tab once that step is done; None when the Plan wasn't paid through Stripe.
    Raises StripeError when Stripe refuses."""
    if billing.stripe is None or not _paid_through_stripe(plan):
        return None
    assert plan is not None and plan.customer is not None
    back = f"{public_url}{BACK}"
    flow: dict[str, str] = {}
    if to == "card":
        flow = {"flow_data[type]": "payment_method_update"}
    elif to == "cancel" and plan.subscription:
        flow = {
            "flow_data[type]": "subscription_cancel",
            "flow_data[subscription_cancel][subscription]": plan.subscription,
        }
    if flow:
        flow |= {
            "flow_data[after_completion][type]": "redirect",
            "flow_data[after_completion][redirect][return_url]": back,
        }
    return await billing.stripe.portal(plan.customer, back, flow)


async def set_renewing(
    billing: Billing,
    plans: Plans,
    plan: Plan | None,
    *,
    renews: bool,
    reason: str | None = None,
) -> Plan | None:
    """`plan` cancelled at the end of the period paid for (`renews` False), or that undone, at
    Stripe and in the Plan at once; None when the Plan wasn't paid through Stripe.
    Raises StripeError when Stripe refuses."""
    if billing.stripe is None or not _paid_through_stripe(plan):
        return None
    assert plan is not None and plan.subscription is not None and plan.customer is not None
    now = await billing.stripe.set_renewing(plan.subscription, renews=renews, reason=reason)
    return plans.set_paid(
        plan.account,
        PaidPlan(
            customer=plan.customer,
            subscription=plan.subscription,
            status=plan.status,
            until=now.until,
            payment_failed_at=plan.payment_failed_at,
            runs_on=plan.runs_on,
            renews=now.renews,
        ),
    )


class NotTheirs(Exception):
    """A SetupIntent of another customer's, or one Stripe hasn't finished."""


async def start_card(billing: Billing, plan: Plan | None) -> dict[str, str] | None:
    """What Stripe's card box opens with for `plan` (`BillingCardStarted`); None when the Plan
    wasn't paid through Stripe or no publishable key is set. Raises StripeError."""
    key = billing.settings().publishable_key
    if billing.stripe is None or key is None or not _paid_through_stripe(plan):
        return None
    assert plan is not None and plan.customer is not None
    return {"client_secret": await billing.stripe.setup_card(plan.customer), "publishable_key": key}


async def save_card(billing: Billing, plan: Plan | None, setup_intent: str) -> Card | None:
    """The card `setup_intent` holds, made the one `plan` is charged to (any invoice still owed
    paid with it); None when the Plan wasn't paid through Stripe. Raises NotTheirs for another
    customer's or an unfinished SetupIntent, StripeError when Stripe refuses."""
    if billing.stripe is None or not _paid_through_stripe(plan):
        return None
    assert plan is not None and plan.customer is not None and plan.subscription is not None
    set_up = await billing.stripe.set_up_card(setup_intent)
    if set_up is None or set_up.customer != plan.customer:
        raise NotTheirs(setup_intent)
    await billing.stripe.use_card(plan.customer, plan.subscription, set_up.payment_method)
    return set_up.card


def _paid_through_stripe(plan: Plan | None) -> bool:
    """A paid Plan with its Stripe customer; a Free plan given after paying keeps the customer but
    has nothing at Stripe to show or manage."""
    return plan is not None and plan.kind == "paid" and plan.customer is not None
