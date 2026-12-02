"""What a Finance card shows of each Stripe change (`stripe_actions`): the record as its guard read
it now (a customer, an invoice, a charge, a subscription, the prices on a payment link) in a few
words and labelled lines, the change, the money involved and what the rep should know before
approving; and what the rep is told once Stripe made it (an invoice's pay page, a payment link's
address). Stripe's amounts arrive as Atlas's money (`stripe.in_money`); the rep's arguments give
theirs as `{amount_minor, currency}`."""

from datetime import UTC, datetime
from typing import Any, cast

from atlas.integrations import money
from atlas.integrations.finance_catalogue import BadArguments, Shown

type Json = dict[str, Any]
type Lines = tuple[tuple[str, str], ...]


def item_of(subscription: Json, item_id: str) -> Json:
    """The subscription's item `item_id` (`si_…`); {} when it has none."""
    items = cast(list[Json], cast(Json, subscription.get("items") or {}).get("data") or [])
    none: Json = {}
    return next((item for item in items if item.get("id") == item_id), none)


def link_prices(arguments: Json) -> Json:
    """The prices a payment link's lines name, for its guard to read."""
    lines = cast(list[Json], arguments.get("lines") or [])
    return {"price_ids": [line["price_id"] for line in lines if line.get("price_id")]}


def customer_create(arguments: Json, current: Json) -> Shown:
    record = f"{arguments['name']} <{arguments['email']}>"
    lines = (
        ("Name", str(arguments["name"])),
        ("Email", str(arguments["email"])),
        ("Phone", str(arguments.get("phone") or "")),
        ("Description", str(arguments.get("description") or "")),
    )
    same = [str(c.get("id")) for c in cast(list[Json], current.get("data") or [])]
    warnings = (
        (f"Stripe already has a customer with this email: {', '.join(same)}.",) if same else ()
    )
    return Shown(record, _filled(lines), None, warnings)


def invoice_create(arguments: Json, current: Json) -> Shown:
    customer = _customer(current)
    rows = cast(list[Json], arguments["lines"])
    lines: list[tuple[str, str]] = [("Customer", customer)]
    for number, row in enumerate(rows, start=1):
        lines.append((f"Line {number}", _invoice_line(row)))
    days = arguments.get("days_until_due") or 30
    lines += [("Due", f"{days} days after it's sent"), ("It stays", "A draft: nothing is sent")]
    warnings = ("Stripe says this customer was deleted.",) if current.get("deleted") else ()
    return Shown(customer, tuple(lines), _total(rows), warnings)


def invoice_finalize(arguments: Json, current: Json) -> Shown:
    record, lines, due = _invoice(current)
    status = str(current.get("status") or "")
    warnings = () if status == "draft" else (f"Stripe says it's {status}, not a draft.",)
    after = ("Then", "Its amount and customer are fixed, and it gets a pay page")
    return Shown(record, (*lines, after), due, warnings)


def invoice_send(arguments: Json, current: Json) -> Shown:
    record, lines, due = _invoice(current)
    status = str(current.get("status") or "")
    warnings: list[str] = []
    if status == "draft":
        warnings.append("It's still a draft: finalize it before Stripe can send it.")
    elif status != "open":
        warnings.append(f"Stripe says it's {status}, so it can't be sent.")
    paid = current.get("amount_paid")
    if _minor(paid) > 0:
        warnings.append(f"Stripe says {_shown(paid)} of it is paid already.")
    to = ("Emailed to", str(current.get("customer_email") or "the customer"))
    return Shown(record, (*lines, to), due, tuple(warnings))


def invoice_void(arguments: Json, current: Json) -> Shown:
    record, lines, due = _invoice(current)
    status = str(current.get("status") or "")
    warnings: list[str] = []
    if status not in ("open", "uncollectible"):
        warnings.append(f"Stripe says it's {status}: only an open invoice can be voided.")
    if _minor(current.get("amount_paid")) > 0:
        warnings.append("Part of it is paid: Stripe won't void it.")
    return Shown(record, (*lines, ("Voiding", "Can't be undone")), due, tuple(warnings))


def payment_link_create(arguments: Json, current: Json) -> Shown:
    prices = {str(p.get("id")): p for p in cast(list[Json], current.get("data") or [])}
    rows = cast(list[Json], arguments["lines"])
    lines: list[tuple[str, str]] = []
    names: list[str] = []
    costs: list[Json | None] = []
    warnings: list[str] = []
    for number, row in enumerate(rows, start=1):
        quantity = int(row.get("quantity") or 1)
        price = prices.get(str(row.get("price_id"))) if row.get("price_id") else None
        if row.get("price_id"):
            name = str((price or {}).get("nickname") or row["price_id"])
            each = cast(Json | None, (price or {}).get("unit_amount"))
            if price is not None and not price.get("active"):
                warnings.append(f"Stripe says the price {row['price_id']} isn't active.")
        else:
            name, given = str(row["name"]), cast(Json, row["amount"])
            each = money.money(int(given["amount_minor"]), str(given["currency"]))
        names.append(name if quantity == 1 else f"{name} × {quantity}")
        costs.append(money.money(_minor(each) * quantity, str(each["currency"])) if each else None)
        lines.append((f"Line {number}", f"{name}: {_shown(each)} × {quantity}"))
    return Shown(", ".join(names), tuple(lines), _sum(costs), tuple(warnings))


def refund(arguments: Json, current: Json) -> Shown:
    currency = str(current.get("currency") or "usd")
    captured = _minor(current.get("amount_captured") or current.get("amount"))
    refunded = _minor(current.get("amount_refunded"))
    given = cast(Json | None, arguments.get("amount"))
    # Stripe reads the amount in the charge's currency, so the card must say that one.
    if given and str(given["currency"]).upper() != currency.upper():
        raise BadArguments(
            f"The charge was in {currency.upper()}, not {str(given['currency']).upper()}: "
            f"give the refund's amount in {currency.upper()}."
        )
    amount = int(given["amount_minor"]) if given else captured - refunded
    back = money.money(amount, currency)
    record = f"{back['display']} of charge {current.get('id')}"
    lines = (
        ("Charge", f"{_shown(current.get('amount'))} on {_day(current.get('created'))}"),
        ("Customer", _customer_of(current)),
        ("Refunded so far", _shown(current.get("amount_refunded")) or "None"),
        ("Refund", back["display"] + ("" if given else ", the rest of it")),
        ("Reason", str(arguments.get("reason") or "")),
    )
    warnings: list[str] = []
    if amount > captured - refunded:
        left = money.money(captured - refunded, currency)["display"]
        warnings.append(f"Only {left} of it is left to refund.")
    if current.get("disputed"):
        warnings.append("This charge is disputed: refunding it won't end the dispute.")
    return Shown(record, _filled(lines), back, tuple(warnings))


def subscription_cancel(arguments: Json, current: Json) -> Shown:
    record, lines = _subscription(current)
    now = arguments.get("when") == "now"
    when = "Now" if now else f"At the end of its period, {_day(current.get('current_period_end'))}"
    warnings: list[str] = []
    status = str(current.get("status") or "")
    if status in ("canceled", "incomplete_expired"):
        warnings.append(f"Stripe says it's {status} already.")
    elif current.get("cancel_at_period_end") and not now:
        warnings.append("Stripe says it's already set to cancel at the end of its period.")
    return Shown(record, (*lines, ("Cancel", when)), None, tuple(warnings))


def subscription_price_change(arguments: Json, current: Json) -> Shown:
    record, lines = _subscription(current)
    item = item_of(current, str(arguments["item_id"]))
    quantity = arguments.get("quantity") or item.get("quantity") or 1
    change = (
        ("Item", str(arguments["item_id"])),
        ("New price", str(arguments["price_id"])),
        ("Quantity", str(quantity) + ("" if arguments.get("quantity") else ", kept")),
        ("Proration", str(arguments.get("proration") or "")),
    )
    warnings: list[str] = []
    if not item:
        warnings.append(f"Stripe says the subscription has no item {arguments['item_id']}.")
    elif cast(Json, item.get("price") or {}).get("id") == arguments["price_id"]:
        warnings.append("Stripe says the item is on that price already.")
    return Shown(record, (*lines, *_filled(change)), None, tuple(warnings))


def customer_made(arguments: Json, answer: Json) -> str:
    return f"Stripe made the customer {answer.get('name')} ({answer.get('id')})."


def invoice_made(arguments: Json, answer: Json) -> str:
    return (
        f"Stripe made draft invoice {answer.get('id')} for {_shown(answer.get('total'))}."
        " Finalize it, then send it."
    )


def invoice_finalized(arguments: Json, answer: Json) -> str:
    return (
        f"Stripe finalized invoice {answer.get('number') or answer.get('id')}. Its pay page:"
        f" {answer.get('hosted_invoice_url')}"
    )


def invoice_sent(arguments: Json, answer: Json) -> str:
    number = answer.get("number") or answer.get("id")
    return f"Stripe sent invoice {number} to {answer.get('customer_email') or 'the customer'}."


def invoice_voided(arguments: Json, answer: Json) -> str:
    return f"Stripe voided invoice {answer.get('number') or answer.get('id')}."


def payment_link_made(arguments: Json, answer: Json) -> str:
    return f"Stripe made the payment link: {answer.get('url')}"


def refunded(arguments: Json, answer: Json) -> str:
    return f"Stripe refunded {_shown(answer.get('amount'))}: {answer.get('status')}."


def subscription_cancelled(arguments: Json, answer: Json) -> str:
    if answer.get("status") == "canceled":
        return "Stripe cancelled the subscription."
    ends = _day(answer.get("current_period_end"))
    return f"Stripe will cancel the subscription at the end of its period, {ends}."


def subscription_price_changed(arguments: Json, answer: Json) -> str:
    return f"Stripe moved the subscription's item to the price {arguments['price_id']}."


def _invoice(current: Json) -> tuple[str, Lines, Json | None]:
    """An invoice as its card shows it: in a few words, its lines, and its amount due."""
    number = str(current.get("number") or current.get("id"))
    customer = _customer_of(current)
    due = cast(Json | None, current.get("amount_due"))
    lines = (
        ("Invoice", number),
        ("Customer", customer),
        ("Amount due", _shown(due)),
        ("Paid", _shown(current.get("amount_paid"))),
        ("Status", str(current.get("status") or "")),
        ("Due", _day(current.get("due_date"))),
    )
    return f"invoice {number} to {customer}, {_shown(due)}", _filled(lines), due if due else None


def _subscription(current: Json) -> tuple[str, Lines]:
    customer = _customer_of(current)
    lines: list[tuple[str, str]] = [
        ("Customer", customer),
        ("Status", str(current.get("status") or "")),
    ]
    for item in cast(list[Json], cast(Json, current.get("items") or {}).get("data") or []):
        price = cast(Json, item.get("price") or {})
        every = cast(Json, price.get("recurring") or {}).get("interval")
        cost = _shown(price.get("unit_amount")) + (f" a {every}" if every else "")
        named = str(price.get("nickname") or price.get("id") or "")
        lines.append((f"Item {item.get('id')}", f"{named}, {cost} × {item.get('quantity') or 1}"))
    lines.append(("Period ends", _day(current.get("current_period_end"))))
    return f"subscription {current.get('id')} for {customer}", _filled(tuple(lines))


def _invoice_line(row: Json) -> str:
    if row.get("price_id"):
        named = row.get("description") or row["price_id"]
        return f"{named}: price {row['price_id']} × {row.get('quantity') or 1}"
    amount = cast(Json, row.get("amount") or {})
    shown = (
        money.money(int(amount["amount_minor"]), str(amount["currency"]))["display"]
        if amount
        else ""
    )
    return f"{row['description']}: {shown}"


def _total(rows: list[Json]) -> Json | None:
    """The lines' amounts added up, when each line has one, in one currency."""
    amounts = [cast(Json | None, row.get("amount")) for row in rows]
    costs = [
        money.money(int(a["amount_minor"]), str(a["currency"])) if a else None for a in amounts
    ]
    return _sum(costs)


def _sum(costs: list[Json | None]) -> Json | None:
    if not costs or any(cost is None for cost in costs):
        return None
    known = cast(list[Json], costs)
    currencies = {str(cost["currency"]) for cost in known}
    if len(currencies) != 1:
        return None
    return money.money(sum(int(cost["amount_minor"]) for cost in known), currencies.pop())


def _customer(current: Json) -> str:
    """A customer in a few words: their name and email, or their id."""
    named = " ".join(
        part
        for part in (
            str(current.get("name") or ""),
            f"<{current['email']}>" if current.get("email") else "",
        )
        if part
    )
    return named or str(current.get("id") or "")


def _customer_of(record: Json) -> str:
    """The customer a record (an invoice, a charge, a subscription) is for."""
    name = record.get("customer_name") or record.get("customer_email")
    customer: object = record.get("customer")
    if isinstance(customer, dict):
        return _customer(cast(Json, customer))
    return str(name or customer or "")


def _shown(value: object) -> str:
    if isinstance(value, dict):
        return str(cast(Json, value).get("display") or "")
    return "" if value is None else str(value)


def _minor(value: object) -> int:
    if isinstance(value, dict):
        return int(cast(Json, value).get("amount_minor") or 0)
    return value if isinstance(value, int) and not isinstance(value, bool) else 0


def _day(seconds: object) -> str:
    if not isinstance(seconds, int | float) or isinstance(seconds, bool):
        return ""
    return datetime.fromtimestamp(seconds, UTC).strftime("%Y-%m-%d")


def _filled(lines: Lines) -> Lines:
    return tuple(line for line in lines if line[1])
