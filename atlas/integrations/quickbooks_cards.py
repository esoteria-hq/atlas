"""What a Finance card shows of each QuickBooks change (`quickbooks_actions`): the record as its
guard read it now (the customers already named so, the customer an invoice is for, the invoice to
email) in a few words and labelled lines, the change, the money involved and what the rep should
know before approving; and what the rep is told once QuickBooks made it. QuickBooks' amounts arrive
as Atlas's money (`quickbooks.in_money`); the rep's arguments give theirs as `{amount_minor,
currency}`."""

from typing import Any, cast

from atlas.integrations import money
from atlas.integrations.finance_catalogue import Shown

type Json = dict[str, Any]


def customer_create(arguments: Json, current: Json) -> Shown:
    name = str(arguments["name"])
    email = str(arguments.get("email") or "")
    lines = (
        ("Name", name),
        ("Email", email),
        ("Company", str(arguments.get("company_name") or "")),
        ("Phone", str(arguments.get("phone") or "")),
    )
    same = [
        str(c.get("Id"))
        for c in cast(list[Json], current.get("Customer") or [])
        if str(c.get("DisplayName") or "").casefold() == name.casefold()
    ]
    warnings = (
        (f"QuickBooks already has a customer named {name} (id {', '.join(same)}): it won't make"
         " another of that name.",)
        if same
        else ()
    )  # fmt: skip
    record = f"{name} <{email}>" if email else name
    return Shown(record, tuple((label, value) for label, value in lines if value), None, warnings)


def customer_made(arguments: Json, answer: Json) -> str:
    return f"QuickBooks made the customer {answer.get('DisplayName')} (id {answer.get('Id')})."


def invoice_create(arguments: Json, current: Json) -> Shown:
    customer = _customer(current)
    rows = cast(list[Json], arguments["lines"])
    lines: list[tuple[str, str]] = [("Customer", customer)]
    totals: list[Json] = []
    for number, row in enumerate(rows, start=1):
        price = cast(Json, row["unit_price"])
        quantity = row.get("quantity") or 1
        each = money.money(int(price["amount_minor"]), str(price["currency"]))
        total = money.money(round(int(price["amount_minor"]) * quantity), str(price["currency"]))
        totals.append(total)
        what = str(row.get("description") or f"Item {row['item_id']}")
        lines.append(
            (
                f"Line {number}",
                f"{what}: {_number(quantity)} × {each['display']} = {total['display']}",
            )
        )
    if arguments.get("due_date"):
        lines.append(("Due", str(arguments["due_date"])))
    if arguments.get("bill_email"):
        lines.append(("Bill email", str(arguments["bill_email"])))
    lines.append(("Emailed", "Not yet: email it on its own card"))
    warnings: list[str] = []
    if current.get("Active") is False:
        warnings.append("QuickBooks says this customer is inactive.")
    theirs = str(cast(Json, current.get("CurrencyRef") or {}).get("value") or "")
    priced = {str(t["currency"]) for t in totals}
    if theirs and priced - {theirs.upper()}:
        warnings.append(f"This customer is billed in {theirs.upper()}, not {', '.join(priced)}.")
    return Shown(customer, tuple(lines), _sum(totals), tuple(warnings))


def invoice_made(arguments: Json, answer: Json) -> str:
    customer = cast(Json, answer.get("CustomerRef") or {}).get("name") or "the customer"
    return (
        f"QuickBooks made invoice {answer.get('DocNumber') or answer.get('Id')} for {customer},"
        f" {_shown(answer.get('TotalAmt'))}. Email it on its own card."
    )


def invoice_email(arguments: Json, current: Json) -> Shown:
    number = str(current.get("DocNumber") or current.get("Id") or arguments["invoice_id"])
    customer = str(cast(Json, current.get("CustomerRef") or {}).get("name") or "")
    total = cast(Json | None, current.get("TotalAmt"))
    to = str(arguments.get("to") or cast(Json, current.get("BillEmail") or {}).get("Address") or "")
    record = ", ".join(part for part in (f"{number} to {customer}" if customer else number,
                                         _shown(total)) if part)  # fmt: skip
    lines = (
        ("Invoice", number),
        ("Customer", customer),
        ("Total", _shown(total)),
        ("Owed", _shown(current.get("Balance"))),
        ("Due", str(current.get("DueDate") or "")),
        ("Emailed to", to or "Nobody: it has no email address"),
    )
    warnings: list[str] = []
    if _minor(current.get("Balance")) <= 0:
        warnings.append("QuickBooks says it's paid.")
    if current.get("EmailStatus") == "EmailSent":
        warnings.append("QuickBooks emailed it before: this sends it again.")
    if not to:
        warnings.append(
            "It has no email address: ask Atlas for a new card saying who to send it to."
        )
    shown = tuple((label, value) for label, value in lines if value)
    return Shown(record, shown, cast(Json | None, current.get("Balance")), tuple(warnings))


def invoice_emailed(arguments: Json, answer: Json) -> str:
    to = cast(Json, answer.get("BillEmail") or {}).get("Address") or arguments.get("to")
    number = answer.get("DocNumber") or answer.get("Id")
    return f"QuickBooks emailed invoice {number} to {to}."


def _customer(customer: Json) -> str:
    name = str(customer.get("DisplayName") or customer.get("Id") or "")
    email = cast(Json, customer.get("PrimaryEmailAddr") or {}).get("Address")
    return f"{name} <{email}>" if email else name


def _number(quantity: object) -> str:
    return f"{quantity:g}" if isinstance(quantity, float) else str(quantity)


def _minor(amount: object) -> int:
    return int(cast(Json, amount)["amount_minor"]) if isinstance(amount, dict) else 0


def _shown(amount: object) -> str:
    return str(cast(Json, amount)["display"]) if isinstance(amount, dict) else ""


def _sum(amounts: list[Json]) -> Json | None:
    """The amounts' total, when they share one currency; None otherwise."""
    currencies = {str(a["currency"]) for a in amounts}
    if len(currencies) != 1:
        return None
    return money.money(sum(int(a["amount_minor"]) for a in amounts), currencies.pop())
