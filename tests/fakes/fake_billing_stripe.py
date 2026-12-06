"""Esoteria's Stripe as the gateway and the builder reach it, on an httpx transport: the full
Plan's $259 a month Price and the Own-key plan's $129 a month one, Checkout sessions, the customer
portal, subscriptions as the 2025-03-31.basil API shows them (their period on their items, moved
by a trial, their card when expanded), invoices, payments and refunds; and events signed as Stripe
signs them."""

import hashlib
import hmac
import json
import time
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import parse_qs

import httpx

PRICE = "price_atlas_monthly"
OWN_KEY_PRICE = "price_atlas_own_key_monthly"
_AMOUNTS = {PRICE: 25900, OWN_KEY_PRICE: 12900}
WEBHOOK_SECRET = "whsec_test"
SECRET_KEY = "sk_test_atlas"


@dataclass
class FakeBillingStripe:
    subscriptions: dict[str, dict[str, Any]] = field(default_factory=dict[str, dict[str, Any]])
    checkouts: list[dict[str, str]] = field(default_factory=list[dict[str, str]])
    portals: list[dict[str, str]] = field(default_factory=list[dict[str, str]])
    cancelled: list[str] = field(default_factory=list[str])
    refunded: list[str] = field(default_factory=list[str])
    # Each customer's payments, the newest first.
    payments: dict[str, list[dict[str, str]]] = field(
        default_factory=dict[str, list[dict[str, str]]]
    )
    reads: int = 0
    price_reads: int = 0
    down: bool = False
    # The card every subscription is charged to, and its customer's default; None: no card.
    card: dict[str, str] | None = None
    customer_card: dict[str, str] | None = None
    # Each customer's invoices, the newest first, as Stripe lists them.
    invoices: dict[str, list[dict[str, Any]]] = field(
        default_factory=dict[str, list[dict[str, Any]]]
    )
    # The form of each subscription's latest update (cancelling or keeping it).
    updates: dict[str, dict[str, str]] = field(default_factory=dict[str, dict[str, str]])
    # SetupIntents for Stripe's card box, by id; each customer's default card; invoices paid.
    setups: dict[str, dict[str, Any]] = field(default_factory=dict[str, dict[str, Any]])
    customer_defaults: dict[str, str] = field(default_factory=dict[str, str])
    paid_invoices: list[str] = field(default_factory=list[str])
    # How many subscription updates still to make and then answer with a 502, as an answer lost
    # on its way back.
    lose_answers: int = 0
    # Raised instead of any answer, as a timeout or a connection that never opened.
    unreachable: Exception | None = None
    # Stripe's answer to every push of a trial's end: a 400 with this message.
    refuse_trials: str | None = None

    def handle(self, request: httpx.Request) -> httpx.Response:
        if request.headers.get("authorization") != f"Bearer {SECRET_KEY}":
            return _error(401, "Invalid API Key provided.")
        if request.url.path.removeprefix("/v1/prices/") in _AMOUNTS:
            self.price_reads += 1
        if self.unreachable is not None:
            raise self.unreachable
        if self.down:
            return _error(500, "Stripe is having a moment.")
        path, form = (
            request.url.path,
            {k: v[0] for k, v in parse_qs(request.content.decode()).items()},
        )
        if path == "/v1/checkout/sessions" and request.method == "POST":
            self.checkouts.append(form)
            return httpx.Response(
                200, json={"url": f"https://checkout.stripe.com/c/pay/cs_{len(self.checkouts)}"}
            )
        if path == "/v1/billing_portal/sessions":
            self.portals.append(form)
            return httpx.Response(200, json={"url": "https://billing.stripe.com/p/session/bps_1"})
        if (named := path.removeprefix("/v1/prices/")) in _AMOUNTS:
            return httpx.Response(
                200,
                json={
                    "id": named,
                    "unit_amount": _AMOUNTS[named],
                    "currency": "usd",
                    "recurring": {"interval": "month"},
                },
            )
        if path.startswith("/v1/subscriptions/"):
            return self._subscription(request, path.removeprefix("/v1/subscriptions/"))
        if path == "/v1/invoices":
            customer = request.url.params.get("customer", "")
            most = int(request.url.params.get("limit", "10"))
            listed = self.invoices.get(customer, [])
            status = request.url.params.get("status")
            if status:
                listed = [invoice for invoice in listed if invoice.get("status") == status]
            return httpx.Response(200, json={"data": listed[:most]})
        if path.startswith("/v1/invoices/") and path.endswith("/pay"):
            invoice = path.removeprefix("/v1/invoices/").removesuffix("/pay")
            if invoice.startswith("in_declined"):
                return _error(402, "Your card was declined.")
            self.paid_invoices.append(invoice)
            return httpx.Response(200, json={"id": invoice, "status": "paid"})
        if path == "/v1/setup_intents" and request.method == "POST":
            made = f"seti_{len(self.setups) + 1}"
            self.setups[made] = {
                "id": made,
                "customer": form["customer"],
                "status": "requires_payment_method",
            }
            return httpx.Response(
                200, json={**self.setups[made], "client_secret": f"{made}_secret_x"}
            )
        if path.startswith("/v1/setup_intents/"):
            found = self.setups.get(path.removeprefix("/v1/setup_intents/"))
            if found is None:
                return _error(404, "No such setupintent")
            return httpx.Response(200, json=found)
        if path.startswith("/v1/customers/") and request.method == "POST":
            method = form.get("invoice_settings[default_payment_method]", "")
            self.customer_defaults[path.removeprefix("/v1/customers/")] = method
            return httpx.Response(200, json={"id": path.removeprefix("/v1/customers/")})
        if path == "/v1/payment_intents":
            customer = request.url.params.get("customer", "")
            return httpx.Response(200, json={"data": self.payments.get(customer, [])})
        if path == "/v1/refunds":
            self.refunded.append(form["payment_intent"])
            return httpx.Response(200, json={"id": "re_1", "status": "succeeded"})
        return _error(404, f"Unrecognized request URL ({request.method}: {path}).")

    def subscribe(
        self,
        account: str,
        *,
        subscription: str = "sub_1",
        customer: str = "cus_1",
        status: str = "active",
        until: float | None = None,
        price: str = PRICE,
    ) -> dict[str, Any]:
        """The subscription a completed Checkout for `account` made, paying `price`, as Stripe now
        has it."""
        ends = until if until is not None else time.time() + 30 * 86_400
        made = {
            "id": subscription,
            "object": "subscription",
            "customer": customer,
            "status": status,
            "metadata": {"account": account},
            "items": {
                "data": [{"id": "si_1", "current_period_end": int(ends), "price": {"id": price}}]
            },
        }
        self.subscriptions[subscription] = made
        self.payments.setdefault(customer, []).insert(
            0, {"id": f"pi_{len(self.payments[customer]) + 1}", "status": "succeeded"}
        )
        return made

    def finish_setup(self, setup: str, card: dict[str, str]) -> None:
        """The user typed `card` into Stripe's box and Stripe finished `setup` with it."""
        self.setups[setup] |= {
            "status": "succeeded",
            "payment_method": {"id": f"pm_{setup}", "card": card},
        }

    def _subscription(self, request: httpx.Request, subscription: str) -> httpx.Response:
        found = self.subscriptions.get(subscription)
        if found is None:
            return _error(404, f"No such subscription: '{subscription}'")
        if request.method == "DELETE":
            found["status"] = "canceled"
            self.cancelled.append(subscription)
        elif request.method == "POST":
            form = {k: v[0] for k, v in parse_qs(request.content.decode()).items()}
            self.updates[subscription] = form
            if "cancel_at_period_end" in form:
                found["cancel_at_period_end"] = form["cancel_at_period_end"] == "true"
            if "trial_end" in form and self.refuse_trials is not None:
                return _error(400, self.refuse_trials)
            if "trial_end" in form:
                # A trial on a live subscription ends its period there and anchors billing to it.
                trial_end = int(form["trial_end"])
                found |= {"trial_end": trial_end, "status": "trialing"}
                for item in found["items"]["data"]:
                    item["current_period_end"] = trial_end
            if self.lose_answers:
                self.lose_answers -= 1
                return _error(502, "Bad gateway.")
        else:
            self.reads += 1
        expanded = request.url.params.get_list("expand[]")
        if "default_payment_method" in expanded:
            card = {"id": "pm_1", "card": self.card} if self.card else None
            found = {**found, "default_payment_method": card}
        if "customer.invoice_settings.default_payment_method" in expanded:
            method = {"id": "pm_2", "card": self.customer_card} if self.customer_card else None
            customer = {
                "id": found["customer"],
                "invoice_settings": {"default_payment_method": method},
            }
            found = {**found, "customer": customer}
        return httpx.Response(200, json=found)


def event(kind: str, thing: dict[str, Any], *, event_id: str = "evt_1") -> dict[str, Any]:
    return {"id": event_id, "object": "event", "type": kind, "data": {"object": thing}}


def checkout_completed(account: str, subscription: str = "sub_1", **more: Any) -> dict[str, Any]:
    return event(
        "checkout.session.completed",
        {
            "object": "checkout.session",
            "id": "cs_1",
            "client_reference_id": account,
            "subscription": subscription,
            "customer": "cus_1",
        },
        **more,
    )


def invoice_failed(subscription: str = "sub_1", **more: Any) -> dict[str, Any]:
    return event(
        "invoice.payment_failed",
        {
            "object": "invoice",
            "id": "in_1",
            "parent": {"subscription_details": {"subscription": subscription}},
        },
        **more,
    )


def signed(body: bytes, *, secret: str = WEBHOOK_SECRET, at: float | None = None) -> str:
    """The Stripe-Signature header Stripe sends with `body`."""
    stamp = int(time.time() if at is None else at)
    signature = hmac.new(secret.encode(), f"{stamp}.".encode() + body, hashlib.sha256).hexdigest()
    return f"t={stamp},v1={signature}"


def as_body(sent: dict[str, Any]) -> bytes:
    return json.dumps(sent).encode()


def _error(status: int, message: str) -> httpx.Response:
    return httpx.Response(status, json={"error": {"message": message, "type": "api_error"}})
