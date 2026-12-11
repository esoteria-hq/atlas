"""Esoteria's Stripe account, as the gateway and the builder use it to sell Plans: Checkout for a
new Plan, cancelling one at its period's end (or undoing that), a new card from Stripe's card
box, the customer portal, the Price shown, a subscription re-read, a refund, an inviter's next
charge pushed back, and the check of the webhook's signature
(docs/adr/2026-10-17-the-gateway-checks-plans-and-a-builder-makes-profiles.md).

Thirteen calls and one HMAC, on our own httpx (the transport tests fake) rather than Stripe's SDK,
with the API version pinned (`VERSION`), whose subscriptions keep their period on their items. The
webhook's events come in its endpoint's own version (2026-07-29.dahlia in test mode), of which
only the ids `subscription_of` and Checkout's `client_reference_id` are read, unchanged from
basil to dahlia; the subscription itself is read again at `VERSION`. Never
the user's own Stripe connection (`ATLAS_STRIPE_SECRET_KEY`, `atlas.integrations`): this is
`BILLING_STRIPE_SECRET_KEY`, which only the gateway and the builder hold.
"""

import hashlib
import hmac
import json
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Literal, cast

import httpx

if TYPE_CHECKING:
    from atlas.gateway.plans import Plan

API = "https://api.stripe.com"
VERSION = "2025-03-31.basil"
SECRET_KEY = "BILLING_STRIPE_SECRET_KEY"
WEBHOOK_SECRET = "BILLING_STRIPE_WEBHOOK_SECRET"
# How old a signed event may be (Stripe's own libraries' default).
TOLERANCE = 300.0
# What a Plan's Stripe subscription carries to name its Account.
ACCOUNT = "account"


class StripeError(Exception):
    """Stripe refused or couldn't be reached; the message is Stripe's."""


class StripeRefused(StripeError):
    """Stripe answered no in a way asking again won't change: a 4xx other than a conflict (409)
    or a rate limit (429), or a call the Plan can't make. A timeout, a lost connection or a 5xx
    is a plain StripeError, worth trying again."""


@dataclass(frozen=True)
class Price:
    """`amount` in the currency's smallest unit (cents)."""

    amount: int
    currency: str
    interval: str

    def shown(self) -> str:
        """As Start your Atlas shows it: "$259 a month"."""
        whole, cents = divmod(self.amount, 100)
        sign = "$" if self.currency == "usd" else f"{self.currency.upper()} "
        money = f"{sign}{whole:,}" if not cents else f"{sign}{whole:,}.{cents:02d}"
        return f"{money} a {self.interval}"


@dataclass(frozen=True)
class Card:
    """`brand` as Stripe names it ("visa"); `last4` its last four digits."""

    brand: str
    last4: str


# Invoices the Billing tab lists: paid, or sent and still owed.
_SHOWN_INVOICES = frozenset({"paid", "open"})


@dataclass(frozen=True)
class Invoice:
    """`id` Stripe's; `at` when Stripe made it (Unix seconds); `amount` in cents, paid or due;
    `url` Stripe's page for it."""

    id: str
    at: float
    amount: int
    currency: str
    paid: bool
    url: str | None

    def shown(self) -> str:
        """As the Billing tab lists it: "$259.00"."""
        whole, cents = divmod(self.amount, 100)
        sign = "$" if self.currency == "usd" else f"{self.currency.upper()} "
        return f"{sign}{whole:,}.{cents:02d}"


@dataclass(frozen=True)
class SetUpCard:
    """A card a SetupIntent finished: whose it is, Stripe's PaymentMethod id, and the card."""

    customer: str
    payment_method: str
    card: Card


type SubscriptionStatus = Literal[
    "incomplete",
    "incomplete_expired",
    "trialing",
    "active",
    "past_due",
    "canceled",
    "unpaid",
    "paused",
]
_SUBSCRIPTION_STATUSES: frozenset[str] = frozenset(
    {
        "incomplete",
        "incomplete_expired",
        "trialing",
        "active",
        "past_due",
        "canceled",
        "unpaid",
        "paused",
    }
)


@dataclass(frozen=True)
class Subscription:
    """`until`: the end of the period paid for; `account`: the Account it was bought for;
    `renews`: Stripe charges it again at `until` (it isn't cancelled); `prices`: the Prices its
    items pay; `trial_end`: the end of a trial, which is how an inviter's next charge is pushed
    back."""

    id: str
    customer: str
    status: SubscriptionStatus
    until: float | None
    account: str | None
    renews: bool
    prices: frozenset[str]
    trial_end: float | None = None


def verified_event(body: bytes, header: str, secret: str, now: float) -> dict[str, Any] | None:
    """The event Stripe signed with `secret` in `header` (`t=<seconds>,v1=<hex>`), sent within
    `TOLERANCE` of `now`; None for anything else."""
    parts = [part.partition("=") for part in header.split(",")]
    stamps = [value for key, _, value in parts if key.strip() == "t"]
    signatures = [value.strip() for key, _, value in parts if key.strip() == "v1"]
    if len(stamps) != 1 or not signatures:
        return None
    try:
        sent = int(stamps[0])
    except ValueError:
        return None
    expected = hmac.new(secret.encode(), f"{sent}.".encode() + body, hashlib.sha256).hexdigest()
    if abs(now - sent) > TOLERANCE or not any(
        hmac.compare_digest(expected, signature) for signature in signatures
    ):
        return None
    try:
        event = json.loads(body)
    except ValueError:
        return None
    return cast(dict[str, Any], event) if isinstance(event, dict) else None


def subscription_of(event: dict[str, Any]) -> str | None:
    """The subscription an event is about, whichever kind of object it carries."""
    found = cast(dict[str, Any], event.get("data", {})).get("object")
    if not isinstance(found, dict):
        return None
    thing = cast(dict[str, Any], found)
    kind = thing.get("object")
    if kind == "subscription":
        named = thing.get("id")
    elif kind == "invoice":
        details = cast(dict[str, Any], thing.get("parent") or {}).get("subscription_details")
        named = cast(dict[str, Any], details or {}).get("subscription") or thing.get("subscription")
    else:
        named = thing.get("subscription")
    return named if isinstance(named, str) and named else None


class Stripe:
    """The gateway's calls, from its event loop."""

    def __init__(self, secret_key: str, transport: httpx.AsyncBaseTransport | None = None):
        self._key = secret_key
        self._transport = transport

    async def checkout(
        self,
        *,
        price: str,
        account: str,
        email: str,
        customer: str | None,
        back: str,
    ) -> str:
        """The address of Stripe's payment page for the Plan, coming back to `back` either way."""
        form = {
            "mode": "subscription",
            "line_items[0][price]": price,
            "line_items[0][quantity]": "1",
            "client_reference_id": account,
            f"subscription_data[metadata][{ACCOUNT}]": account,
            "automatic_tax[enabled]": "true",
            "success_url": f"{back}{'&' if '?' in back else '?'}paid=1",
            "cancel_url": back,
        }
        if customer:
            form |= {"customer": customer, "customer_update[address]": "auto"}
        else:
            form["customer_email"] = email
        made = await self._call("POST", "/v1/checkout/sessions", form)
        return str(made["url"])

    async def portal(self, customer: str, back: str, flow: dict[str, str] | None = None) -> str:
        """The address of Stripe's page where the customer manages their Plan, opened at one step
        of it when `flow` names one (Stripe's `flow_data` fields)."""
        made = await self._call(
            "POST",
            "/v1/billing_portal/sessions",
            {"customer": customer, "return_url": back, **(flow or {})},
        )
        return str(made["url"])

    async def card(self, subscription: str) -> Card | None:
        """The card the subscription is charged to: its own, else its customer's default (where
        the portal's Update card puts a new one); None when neither has a card."""
        found = await self._call(
            "GET",
            f"/v1/subscriptions/{subscription}",
            params=(
                ("expand[]", "default_payment_method"),
                ("expand[]", "customer.invoice_settings.default_payment_method"),
            ),
        )
        customer = found.get("customer")
        settings = (
            cast(dict[str, Any], customer).get("invoice_settings")
            if isinstance(customer, dict)
            else None
        )
        for method in (
            found.get("default_payment_method"),
            cast(dict[str, Any], settings).get("default_payment_method")
            if isinstance(settings, dict)
            else None,
        ):
            held = cast(dict[str, Any], method).get("card") if isinstance(method, dict) else None
            if isinstance(held, dict):
                card = cast(dict[str, Any], held)
                return Card(str(card.get("brand", "")), str(card.get("last4", "")))
        return None

    async def invoices(self, customer: str, most: int) -> list[Invoice]:
        """The customer's newest `most` invoices that were sent, paid or still owed (drafts,
        voided and written-off ones left out), newest first."""
        found = await self._call(
            "GET", "/v1/invoices", params=(("customer", customer), ("limit", str(most * 4)))
        )
        sent = [
            invoice
            for invoice in cast(list[dict[str, Any]], found.get("data", []))
            if invoice.get("status") in _SHOWN_INVOICES
        ]
        return [
            Invoice(
                str(invoice.get("id", "")),
                float(invoice["created"]),
                int(invoice.get("amount_paid") or invoice.get("amount_due") or 0),
                str(invoice.get("currency", "usd")),
                invoice.get("status") == "paid",
                invoice.get("hosted_invoice_url"),
            )
            for invoice in sent[:most]
        ]

    async def setup_card(self, customer: str) -> str:
        """The client secret of a SetupIntent for the customer's next card, which Stripe's card
        box on Atlas's page finishes."""
        made = await self._call(
            "POST",
            "/v1/setup_intents",
            {"customer": customer, "usage": "off_session", "payment_method_types[]": "card"},
        )
        return str(made["client_secret"])

    async def set_up_card(self, setup_intent: str) -> SetUpCard | None:
        """The card a finished SetupIntent holds, with its customer; None until it succeeded."""
        found = await self._call(
            "GET", f"/v1/setup_intents/{setup_intent}", params=(("expand[]", "payment_method"),)
        )
        method = found.get("payment_method")
        held = cast(dict[str, Any], method).get("card") if isinstance(method, dict) else None
        if found.get("status") != "succeeded" or not isinstance(held, dict):
            return None
        card = cast(dict[str, Any], held)
        return SetUpCard(
            str(found.get("customer", "")),
            str(cast(dict[str, Any], method)["id"]),
            Card(str(card.get("brand", "")), str(card.get("last4", ""))),
        )

    async def use_card(self, customer: str, subscription: str, payment_method: str) -> None:
        """`payment_method` charged from now on: the customer's default and the subscription's,
        and any invoice still owed paid with it. The card stays saved when Stripe declines what's
        owed; Stripe then retries that invoice on its own schedule."""
        await self._call(
            "POST",
            f"/v1/customers/{customer}",
            {"invoice_settings[default_payment_method]": payment_method},
        )
        await self._call(
            "POST", f"/v1/subscriptions/{subscription}", {"default_payment_method": payment_method}
        )
        owed = await self._call(
            "GET", "/v1/invoices", params=(("customer", customer), ("status", "open"))
        )
        for invoice in cast(list[dict[str, Any]], owed.get("data", [])):
            try:
                await self._call("POST", f"/v1/invoices/{invoice['id']}/pay")
            except StripeError:
                continue

    async def cancel(self, subscription: str) -> None:
        """The subscription ended now, with no refund: its user deleted their Account."""
        await self._call("DELETE", f"/v1/subscriptions/{subscription}")

    async def price(self, price: str) -> Price:
        found = await self._call("GET", f"/v1/prices/{price}")
        recurring = cast(dict[str, Any], found.get("recurring") or {})
        return Price(
            int(found["unit_amount"]), str(found["currency"]), str(recurring.get("interval", ""))
        )

    async def subscription(self, subscription: str) -> Subscription:
        return _subscription(await self._call("GET", f"/v1/subscriptions/{subscription}"))

    async def set_renewing(
        self, subscription: str, *, renews: bool, reason: str | None = None
    ) -> Subscription:
        """The subscription cancelled at the end of the period paid for (`renews` False, with
        the user's `reason` as Stripe's cancellation feedback), or that undone; as Stripe now has
        it."""
        form = {"cancel_at_period_end": "false" if renews else "true"}
        if reason and not renews:
            form["cancellation_details[feedback]"] = reason
        return _subscription(await self._call("POST", f"/v1/subscriptions/{subscription}", form))

    async def _call(
        self,
        method: str,
        path: str,
        form: dict[str, str] | None = None,
        *,
        params: tuple[tuple[str, str], ...] | None = None,
    ) -> dict[str, Any]:
        async with httpx.AsyncClient(transport=self._transport, timeout=15) as client:
            try:
                answer = await client.request(
                    method,
                    API + path,
                    data=form,
                    params=params,
                    headers=_headers(self._key),
                )
            except httpx.HTTPError as unreachable:
                raise StripeError(f"Stripe couldn't be reached: {unreachable}") from unreachable
        return _answered(answer)


class Payments:
    """The builder's calls, from its own thread: a Plan whose build failed refunded in full, a
    Plan whose grace ran out cancelled so Stripe charges it no more, and an inviter's next charge
    pushed back."""

    def __init__(self, secret_key: str, transport: httpx.BaseTransport | None = None):
        self._key = secret_key
        self._transport = transport

    def subscription(self, plan: "Plan") -> Subscription:
        """The Plan's subscription as Stripe has it now."""
        return _subscription(self._call("GET", f"/v1/subscriptions/{_subscribed(plan)}"))

    def charge_at(self, plan: "Plan", at: float) -> Subscription:
        """The Plan's next charge moved to `at`, nothing charged or credited for the move: a
        trial to `at` with no proration, which moves Stripe's billing anchor there too, so later
        charges keep to that day of the month. Asking again for the same `at` changes nothing."""
        form = {"trial_end": str(int(at)), "proration_behavior": "none"}
        return _subscription(self._call("POST", f"/v1/subscriptions/{_subscribed(plan)}", form))

    def cancel(self, plan: "Plan") -> None:
        """The Plan's subscription ended now, with no refund."""
        self._call("DELETE", f"/v1/subscriptions/{_subscribed(plan)}")

    def refund(self, plan: "Plan") -> None:
        """The subscription cancelled now, and the customer's latest payment refunded in full:
        a Plan whose Atlas couldn't be built was paid once."""
        if not plan.customer:
            raise StripeRefused("the Plan has no Stripe customer")
        self.cancel(plan)
        paid = self._call(
            "GET", "/v1/payment_intents", params={"customer": plan.customer, "limit": "10"}
        )
        succeeded = [
            intent
            for intent in cast(list[dict[str, Any]], paid.get("data", []))
            if intent.get("status") == "succeeded"
        ]
        if not succeeded:
            raise StripeError(f"no payment of {plan.customer}'s to refund")
        self._call("POST", "/v1/refunds", {"payment_intent": str(succeeded[0]["id"])})

    def _call(
        self,
        method: str,
        path: str,
        form: dict[str, str] | None = None,
        *,
        params: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        with httpx.Client(transport=self._transport, timeout=15) as client:
            try:
                answer = client.request(
                    method, API + path, data=form, params=params, headers=_headers(self._key)
                )
            except httpx.HTTPError as unreachable:
                raise StripeError(f"Stripe couldn't be reached: {unreachable}") from unreachable
        return _answered(answer)


def _subscribed(plan: "Plan") -> str:
    if not plan.subscription:
        raise StripeRefused("the Plan has no Stripe subscription")
    return plan.subscription


def _subscription(found: dict[str, Any]) -> Subscription:
    items = cast(list[dict[str, Any]], cast(dict[str, Any], found["items"])["data"])
    ends = [item["current_period_end"] for item in items if "current_period_end" in item]
    metadata = cast(dict[str, Any], found.get("metadata") or {})
    raw_status = str(found["status"])
    status: SubscriptionStatus = (
        cast(SubscriptionStatus, raw_status)
        if raw_status in _SUBSCRIPTION_STATUSES
        else "incomplete"
    )
    return Subscription(
        str(found["id"]),
        str(found["customer"]),
        status,
        float(max(ends)) if ends else None,
        metadata.get(ACCOUNT),
        not found.get("cancel_at_period_end") and found.get("cancel_at") is None,
        frozenset(
            str(cast(dict[str, Any], item.get("price") or {}).get("id", "")) for item in items
        )
        - {""},
        float(found["trial_end"]) if found.get("trial_end") else None,
    )


def _headers(key: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {key}", "Stripe-Version": VERSION}


def _answered(answer: httpx.Response) -> dict[str, Any]:
    try:
        body = cast(dict[str, Any], answer.json())
    except ValueError:
        body = {}
    if answer.status_code >= 400:
        error = cast(dict[str, Any], body.get("error") or {})
        said = str(error.get("message") or f"Stripe answered {answer.status_code}")
        if answer.status_code < 500 and answer.status_code not in (409, 429):
            raise StripeRefused(said)
        raise StripeError(said)
    return body
