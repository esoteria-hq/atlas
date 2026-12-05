"""Atlas's catalogue of Stripe's API, the allow-list (`.scratch/finance-connections/catalogue.md`,
Stripe): what the rep may read (customers, invoices and whether they're paid, charges, payment
intents, refunds, disputes, subscriptions, payment links, products, prices and the balance) and
the changes each made on a Finance card (a customer, an invoice made with its lines, finalized,
sent or voided, a payment link, a refund whole or part, a subscription cancelled or moved to
another price). Each action's scope is the Stripe App permission it needs.

Never in it: payouts, transfers, top-ups, balance transactions, payment intents made, confirmed or
captured, payment methods, a customer's balance, credit notes, coupons, products or prices made,
anything deleted, and anything of Issuing.

Atlas's arguments name ids as `<record>_id` and money as `{amount_minor, currency}`; Stripe's are
renamed here (`customer`, `charge`, an amount's minor units and lowercase currency). What each
change's card shows, and the words once it is made, are in `stripe_cards`.
"""

from datetime import UTC, datetime
from typing import Any, cast

from atlas.integrations import stripe_cards as cards
from atlas.integrations.finance_api import Request, Send, Steps
from atlas.integrations.finance_catalogue import NO_ARGUMENTS, Catalogue, FinanceAction
from atlas.integrations.url_parts import segment

type Json = dict[str, Any]

_MONEY = {
    "type": "object",
    "description": "In the currency's minor units: $50.00 is {amount_minor: 5000, currency: USD}.",
    "properties": {"amount_minor": {"type": "integer"}, "currency": {"type": "string"}},
    "required": ["amount_minor", "currency"],
}
_LIMIT = {"type": "integer", "description": "At most this many, up to 100. Default 10."}
_AFTER = {"type": "string", "description": "The last id of the page before, for the next."}
_ACTIVE = {"type": "boolean", "description": "Only active ones (true) or archived (false)."}
_DATE = {"type": "string", "description": "A day, YYYY-MM-DD."}
_ID = {"type": "string"}
_INVOICE_STATUS = ["draft", "open", "paid", "uncollectible", "void"]
_SUBSCRIPTION_STATUS = ["active", "past_due", "unpaid", "canceled", "trialing", "all"]
# What Stripe calls Atlas's id arguments.
_STRIPE_NAMES = {
    "customer_id": "customer",
    "subscription_id": "subscription",
    "payment_intent_id": "payment_intent",
    "charge_id": "charge",
    "product_id": "product",
    "price_id": "price",
}
# An invoice is due this many days after it is sent when the rep doesn't say.
_DUE_IN_DAYS = 30


def _object(properties: Json, *required: str) -> Json:
    return {"type": "object", "properties": properties, "required": list(required)}


def _stripe_names(arguments: Json) -> Json:
    """Atlas's arguments as Stripe names them (so a read's path names `{customer}`, not
    `{customer_id}`); a list's `created_after` day as `created[gte]`."""
    named = {_STRIPE_NAMES.get(name, name): value for name, value in arguments.items()}
    after = named.pop("created_after", None)
    if after:
        day = datetime.strptime(str(after), "%Y-%m-%d").replace(tzinfo=UTC)
        named["created"] = {"gte": int(day.timestamp())}
    return named


def _by_email(arguments: Json) -> Json:
    return {"email": arguments["email"]}


def _read(name: str, call: str, permission: str, description: str, **more: Any) -> FinanceAction:
    return FinanceAction(
        name=name,
        kind="read",
        description=description,
        call=call,
        server_arguments=_stripe_names,
        scopes=(permission,),
        **more,
    )


def _change(name: str, call: str, permission: str, description: str, **more: Any) -> FinanceAction:
    return FinanceAction(
        name=name, kind="change", description=description, call=call, scopes=(permission,), **more
    )


def _path(template: str, **ids: str) -> str:
    for name, value in ids.items():
        template = template.replace("{" + name + "}", segment(value))
    return template


async def _customers_search(send: Send, arguments: Json) -> Json:
    """By email alone, the customers list's exact match (no search lag, and in every country);
    by name, Stripe's search."""
    email, name = arguments.get("email"), arguments.get("name")
    if email and not name:
        return await send(Request("GET", "/v1/customers", {"email": email}, "GET /v1/customers"))
    words = [f'{field}~"{str(value).replace(chr(34), "")}"' for field, value in
             (("name", name), ("email", email)) if value]  # fmt: skip
    query = {"query": " AND ".join(words)}
    return await send(Request("GET", "/v1/customers/search", query, "GET /v1/customers/search"))


async def _prices_get(send: Send, arguments: Json) -> Json:
    prices = [
        await send(
            Request("GET", _path("/v1/prices/{id}", id=str(price)), {}, "GET /v1/prices/{id}")
        )
        for price in cast(list[object], arguments.get("price_ids") or [])
    ]
    return {"object": "list", "data": prices}


async def _invoice_create(send: Send, arguments: Json) -> Json:
    """A draft invoice sent to the customer to pay (never charged automatically, never advanced
    by Stripe on its own), then its lines."""
    lines = cast(list[Json], arguments["lines"])
    currency = next(
        (cast(Json, line["amount"])["currency"] for line in lines if line.get("amount")), None
    )
    made = await send(
        Request(
            "POST",
            "/v1/invoices",
            {
                "customer": arguments["customer_id"],
                "collection_method": "send_invoice",
                "auto_advance": False,
                "days_until_due": arguments.get("days_until_due") or _DUE_IN_DAYS,
                "description": arguments.get("description"),
                "currency": str(currency).lower() if currency else None,
            },
            "POST /v1/invoices",
        )
    )
    rows = [_invoice_line(line) for line in lines]
    path = _path("/v1/invoices/{id}/add_lines", id=str(made["id"]))
    return await send(Request("POST", path, {"lines": rows}, "POST /v1/invoices/{id}/add_lines"))


def _invoice_line(line: Json) -> Json:
    """An invoice line as Stripe's add_lines takes it: a price and quantity, or a whole amount."""
    if line.get("price_id"):
        row = {"pricing": {"price": line["price_id"]}, "quantity": line.get("quantity") or 1}
        return {"description": line.get("description"), **row}
    return {
        "description": line["description"],
        "amount": cast(Json, line["amount"])["amount_minor"],
    }


def _payment_link_arguments(arguments: Json) -> Json:
    items: list[Json] = []
    for line in cast(list[Json], arguments["lines"]):
        quantity = line.get("quantity") or 1
        if line.get("price_id"):
            items.append({"price": line["price_id"], "quantity": quantity})
            continue
        amount = cast(Json, line["amount"])
        price_data = {
            "currency": str(amount["currency"]).lower(),
            "unit_amount": amount["amount_minor"],
            "product_data": {"name": line["name"]},
        }
        items.append({"price_data": price_data, "quantity": quantity})
    return {"line_items": items}


def _refund_arguments(arguments: Json) -> Json:
    amount = cast(Json | None, arguments.get("amount"))
    return {
        "charge": arguments["charge_id"],
        "amount": amount["amount_minor"] if amount else None,
        "reason": arguments.get("reason"),
    }


async def _subscription_cancel(send: Send, arguments: Json) -> Json:
    """Now, or (the default) at the end of the period the customer has paid for."""
    path = _path("/v1/subscriptions/{id}", id=str(arguments["subscription_id"]))
    if arguments.get("when") == "now":
        return await send(Request("DELETE", path, {}, "DELETE /v1/subscriptions/{id}"))
    change = {"cancel_at_period_end": True}
    return await send(Request("POST", path, change, "POST /v1/subscriptions/{id}"))


async def _subscription_price_change(send: Send, arguments: Json) -> Json:
    """The item moved to the new price, keeping its quantity unless the rep gave one: Stripe
    otherwise resets it to 1."""
    path = _path("/v1/subscriptions/{id}", id=str(arguments["subscription_id"]))
    quantity = arguments.get("quantity")
    if quantity is None:
        now = await send(Request("GET", path, {}, "GET /v1/subscriptions/{id}"))
        quantity = cards.item_of(now, str(arguments["item_id"])).get("quantity") or 1
    item = {"id": arguments["item_id"], "price": arguments["price_id"], "quantity": quantity}
    change = {"items": [item], "proration_behavior": arguments.get("proration")}
    return await send(Request("POST", path, change, "POST /v1/subscriptions/{id}"))


_INVOICE_LINE = _object(
    {
        "description": {"type": "string"},
        "amount": {**_MONEY, "description": "The line's whole amount, when it has no price_id."},
        "price_id": {"type": "string", "description": "A Stripe price, instead of an amount."},
        "quantity": {"type": "integer", "description": "Of the price; default 1."},
    },
    "description",
)
_LINK_LINE = _object(
    {
        "price_id": {"type": "string", "description": "A Stripe price."},
        "name": {"type": "string", "description": "What is sold, when it has no price_id."},
        "amount": {**_MONEY, "description": "Its price each, when it has no price_id."},
        "quantity": {"type": "integer", "description": "Default 1."},
    }
)

_READS = (
    _read("customers_search", "GET /v1/customers/search", "customer_read",
          "Stripe customers by email or by name (words in it): id, name, email.",
          arguments=_object({"email": {"type": "string"}, "name": {"type": "string"}})),
    _read("customer_get", "GET /v1/customers/{customer}", "customer_read",
          "One Stripe customer.", arguments=_object({"customer_id": _ID}, "customer_id")),
    _read("invoices_list", "GET /v1/invoices", "invoice_read",
          "Invoices, newest first, of a customer or a subscription: number, status (paid or"
          " not), amount due and paid, due date and their pay page. \"Has Acme paid?\"",
          arguments=_object({"customer_id": _ID, "subscription_id": _ID,
                             "status": {"type": "string", "enum": _INVOICE_STATUS},
                             "limit": _LIMIT, "starting_after": _AFTER})),
    _read("invoice_get", "GET /v1/invoices/{invoice_id}", "invoice_read",
          "One invoice with its lines: status, amount due and paid, due date, pay page.",
          arguments=_object({"invoice_id": _ID}, "invoice_id")),
    _read("charges_list", "GET /v1/charges", "charge_read",
          "Charges, newest first: amount, what's refunded, status and whether disputed.",
          arguments=_object({"customer_id": _ID, "payment_intent_id": _ID,
                             "created_after": _DATE, "limit": _LIMIT})),
    _read("charge_get", "GET /v1/charges/{charge}", "charge_read", "One charge.",
          arguments=_object({"charge_id": _ID}, "charge_id")),
    _read("payment_intents_list", "GET /v1/payment_intents", "payment_intent_read",
          "Payment intents, newest first: amount, status and the charge they made.",
          arguments=_object({"customer_id": _ID, "limit": _LIMIT})),
    _read("subscriptions_list", "GET /v1/subscriptions", "subscription_read",
          "Subscriptions: status, items with their price and quantity, current period.",
          arguments=_object({"customer_id": _ID, "price_id": _ID,
                             "status": {"type": "string", "enum": _SUBSCRIPTION_STATUS},
                             "limit": _LIMIT})),
    _read("subscription_get", "GET /v1/subscriptions/{subscription}", "subscription_read",
          "One subscription, with its items (si_…), each item's price and quantity.",
          arguments=_object({"subscription_id": _ID}, "subscription_id")),
    _read("payment_links_list", "GET /v1/payment_links", "payment_links_read",
          "Payment links: address and whether active.",
          arguments=_object({"active": _ACTIVE, "limit": _LIMIT})),
    _read("refunds_list", "GET /v1/refunds", "charge_read", "Refunds of a charge or payment.",
          arguments=_object({"charge_id": _ID, "payment_intent_id": _ID, "limit": _LIMIT})),
    _read("disputes_list", "GET /v1/disputes", "dispute_read",
          "Disputes (chargebacks): amount, reason, status and when evidence is due.",
          arguments=_object({"charge_id": _ID, "payment_intent_id": _ID, "limit": _LIMIT})),
    _read("balance_get", "GET /v1/balance", "balance_read",
          "The account's Stripe balance: available and pending, in each currency.",
          arguments=NO_ARGUMENTS),
    _read("products_list", "GET /v1/products", "product_read", "Products: name and default price.",
          arguments=_object({"active": _ACTIVE, "limit": _LIMIT})),
    _read("prices_list", "GET /v1/prices", "plan_read",
          "Prices, of a product or all: amount, currency, interval, whether active.",
          arguments=_object({"product_id": _ID, "active": _ACTIVE, "limit": _LIMIT})),
    _read("prices_get", "GET /v1/prices/{id}", "plan_read", "Prices by their ids.",
          arguments=_object({"price_ids": {"type": "array", "items": _ID}}, "price_ids")),
)  # fmt: skip

_CHANGES = (
    _change("customer_create", "POST /v1/customers", "customer_write",
            "Make a Stripe customer.",
            arguments=_object({"name": {"type": "string"}, "email": {"type": "string"},
                               "phone": {"type": "string"}, "description": {"type": "string"},
                               "address": _object({"line1": _ID, "line2": _ID, "city": _ID,
                                                   "state": _ID, "postal_code": _ID,
                                                   "country": _ID})},
                              "name", "email"),
            guard="customers_search", guard_arguments=_by_email,
            card="Make the Stripe customer {record}", shown=cards.customer_create,
            made=cards.customer_made),
    _change("invoice_create", "POST /v1/invoices", "invoice_write",
            "Make a draft invoice for a customer, with its lines, to be sent for them to pay."
            " Finalize it, then send it, each on its own card.",
            arguments=_object({"customer_id": _ID,
                               "lines": {"type": "array", "items": _INVOICE_LINE},
                               "days_until_due": {"type": "integer",
                                                  "description": "Default 30."},
                               "description": {"type": "string"}},
                              "customer_id", "lines"),
            guard="customer_get", card="Make a draft invoice for {record}",
            shown=cards.invoice_create, holds=("deleted",), made=cards.invoice_made),
    _change("invoice_finalize", "POST /v1/invoices/{invoice_id}/finalize", "invoice_write",
            "Finalize a draft invoice: its amount and customer are fixed and it gets a pay page.",
            arguments=_object({"invoice_id": _ID}, "invoice_id"),
            guard="invoice_get", card="Finalize {record}", shown=cards.invoice_finalize,
            holds=("status", "amount_due"), made=cards.invoice_finalized),
    _change("invoice_send", "POST /v1/invoices/{invoice_id}/send", "invoice_write",
            "Email a finalized, unpaid invoice to its customer.",
            arguments=_object({"invoice_id": _ID}, "invoice_id"),
            guard="invoice_get", card="Send {record}", shown=cards.invoice_send,
            holds=("status", "amount_paid"), made=cards.invoice_sent),
    _change("invoice_void", "POST /v1/invoices/{invoice_id}/void", "invoice_write",
            "Void an open, unpaid invoice. It can't be undone.",
            arguments=_object({"invoice_id": _ID}, "invoice_id"),
            guard="invoice_get", card="Void {record}", shown=cards.invoice_void,
            holds=("status", "amount_paid"), made=cards.invoice_voided),
    _change("payment_link_create", "POST /v1/payment_links", "payment_links_write",
            "Make a payment link to send a buyer: up to 20 lines, each a price or a name and"
            " amount.",
            arguments=_object({"lines": {"type": "array", "items": _LINK_LINE}}, "lines"),
            server_arguments=_payment_link_arguments,
            guard="prices_get", guard_arguments=cards.link_prices,
            card="Make a payment link for {record}", shown=cards.payment_link_create,
            made=cards.payment_link_made),
    _change("refund", "POST /v1/refunds", "charge_write",
            "Refund a charge, whole (no amount) or in part.",
            arguments=_object({"charge_id": _ID, "amount": _MONEY,
                               "reason": {"type": "string", "enum": [
                                   "duplicate", "fraudulent", "requested_by_customer"]}},
                              "charge_id"),
            server_arguments=_refund_arguments,
            guard="charge_get", card="Refund {record}", shown=cards.refund,
            holds=("amount_refunded", "disputed"), made=cards.refunded),
    _change("subscription_cancel", "DELETE /v1/subscriptions/{subscription_id}",
            "subscription_write",
            "Cancel a subscription now, or (the default) at the end of its paid period.",
            arguments=_object({"subscription_id": _ID,
                               "when": {"type": "string", "enum": ["now", "period_end"]}},
                              "subscription_id"),
            guard="subscription_get", card="Cancel {record}", shown=cards.subscription_cancel,
            holds=("status", "cancel_at_period_end"), made=cards.subscription_cancelled),
    _change("subscription_price_change", "POST /v1/subscriptions/{subscription_id}",
            "subscription_write",
            "Move a subscription's item to another price, keeping its quantity unless given.",
            arguments=_object({"subscription_id": _ID, "item_id": _ID, "price_id": _ID,
                               "quantity": {"type": "integer"},
                               "proration": {"type": "string", "enum": [
                                   "create_prorations", "always_invoice", "none"]}},
                              "subscription_id", "item_id", "price_id"),
            guard="subscription_get", card="Change the price of {record}",
            shown=cards.subscription_price_change, holds=("items",),
            made=cards.subscription_price_changed),
)  # fmt: skip

CATALOGUE = Catalogue(provider="stripe", actions=(*_READS, *_CHANGES))

STEPS: dict[str, Steps] = {
    "customers_search": _customers_search,
    "prices_get": _prices_get,
    "invoice_create": _invoice_create,
    "subscription_cancel": _subscription_cancel,
    "subscription_price_change": _subscription_price_change,
}
