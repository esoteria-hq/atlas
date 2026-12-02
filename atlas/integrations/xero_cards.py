"""What a Finance card shows of each Xero change (`xero_actions`): the record as its guard read it
now (the contacts already named so, the contact an invoice is for, the invoice to email) in a few
words and labelled lines, the change, the money involved and what the rep should know before
approving; and what the rep is told once Xero made it. Xero's amounts arrive as Atlas's money
(`xero.in_money`); the rep's arguments give theirs as `{amount_minor, currency}`."""

import re
from datetime import UTC, datetime
from typing import Any, cast

from atlas.integrations import money
from atlas.integrations.finance_catalogue import Shown

type Json = dict[str, Any]

# The statuses Xero emails an invoice in: approved, or approved and paid.
EMAILABLE = frozenset({"SUBMITTED", "AUTHORISED", "PAID"})


def contact_create(arguments: Json, current: Json) -> Shown:
    name = str(arguments["name"])
    email = str(arguments.get("email") or "")
    lines = (("Name", name), ("Email", email), ("Phone", str(arguments.get("phone") or "")))
    same = [
        str(c.get("ContactID"))
        for c in cast(list[Json], current.get("Contacts") or [])
        if str(c.get("Name") or "").casefold() == name.casefold()
        and c.get("ContactStatus", "ACTIVE") == "ACTIVE"
    ]
    warnings = (
        (f"Xero already has a contact named {name}: it won't make another of that name.",)
        if same
        else ()
    )
    record = f"{name} <{email}>" if email else name
    return Shown(record, tuple((label, value) for label, value in lines if value), None, warnings)


def contact_made(arguments: Json, answer: Json) -> str:
    return f"Xero made the contact {answer.get('Name')} (id {answer.get('ContactID')})."


def invoice_create(arguments: Json, current: Json) -> Shown:
    contact = _contact(current)
    rows = cast(list[Json], arguments["lines"])
    lines: list[tuple[str, str]] = [("Contact", contact)]
    totals: list[Json] = []
    for number, row in enumerate(rows, start=1):
        price = cast(Json, row["unit_amount"])
        quantity = row["quantity"]
        each = money.money(int(price["amount_minor"]), str(price["currency"]))
        total = money.money(round(int(price["amount_minor"]) * quantity), str(price["currency"]))
        totals.append(total)
        account = f" (account {row['account_code']})" if row.get("account_code") else ""
        lines.append(
            (
                f"Line {number}",
                f"{row['description']}{account}: {_number(quantity)} × {each['display']}"
                f" = {total['display']}",
            )
        )
    for label, key in (("Due", "due_date"), ("Reference", "reference")):
        if arguments.get(key):
            lines.append((label, str(arguments[key])))
    approve = bool(arguments.get("approve"))
    lines.append(("Status", "Approved, so it can be emailed" if approve else "Draft"))
    lines.append(("Emailed", "Not yet: email it on its own card"))
    return Shown(contact, tuple(lines), _sum(totals), tuple(_invoice_warnings(arguments, current)))


def _invoice_warnings(arguments: Json, current: Json) -> list[str]:
    rows = cast(list[Json], arguments["lines"])
    warnings: list[str] = []
    if current.get("ContactStatus") == "ARCHIVED":
        warnings.append("Xero says this contact is archived.")
    priced = sorted({str(cast(Json, r["unit_amount"])["currency"]).upper() for r in rows})
    if len(priced) > 1:
        warnings.append(
            f"Its lines are priced in {', '.join(priced)}: a Xero invoice is in one currency."
        )
    theirs = str(current.get("DefaultCurrency") or "").upper()
    if theirs and priced and priced != [theirs]:
        warnings.append(f"This contact is billed in {theirs}, not {', '.join(priced)}.")
    if arguments.get("approve") and any(not r.get("account_code") for r in rows):
        warnings.append("Xero approves an invoice only when every line names its sales account.")
    return warnings


def invoice_made(arguments: Json, answer: Json) -> str:
    contact = cast(Json, answer.get("Contact") or {}).get("Name") or "the contact"
    number = answer.get("InvoiceNumber") or answer.get("InvoiceID")
    status = (
        "approved: email it on its own card"
        if answer.get("Status") == "AUTHORISED"
        else "as a draft: approve it in Xero before emailing it"
    )
    return f"Xero made invoice {number} for {contact}, {_shown(answer.get('Total'))}, {status}."


def invoice_email(arguments: Json, current: Json) -> Shown:
    number = str(
        current.get("InvoiceNumber") or current.get("InvoiceID") or arguments["invoice_id"]
    )
    contact = cast(Json, current.get("Contact") or {})
    name, to = str(contact.get("Name") or ""), str(contact.get("EmailAddress") or "")
    total = _shown(current.get("Total"))
    record = ", ".join(part for part in (f"{number} to {name}" if name else number, total) if part)
    lines = (
        ("Invoice", number),
        ("Contact", name),
        ("Total", total),
        ("Owed", _shown(current.get("AmountDue"))),
        ("Due", day(current, "DueDate")),
        ("Status", str(current.get("Status") or "")),
        ("Emailed to", to or "Nobody: its contact has no email address"),
    )
    warnings: list[str] = []
    if current.get("Type", "ACCREC") != "ACCREC":
        warnings.append("It isn't a sales invoice: Xero emails only those.")
    if current.get("Status") not in EMAILABLE:
        warnings.append(
            f"Xero emails only an approved invoice, and this one is {current.get('Status')}:"
            " approve it in Xero first."
        )
    if _minor(current.get("AmountDue")) <= 0:
        warnings.append("Xero says nothing is owed on it.")
    if current.get("SentToContact"):
        warnings.append("Xero sent it before: this sends it again.")
    if not to:
        warnings.append("Its contact has no email address: add one in Xero first.")
    shown = tuple((label, value) for label, value in lines if value)
    return Shown(record, shown, cast(Json | None, current.get("AmountDue")), tuple(warnings))


def invoice_emailed(arguments: Json, answer: Json) -> str:
    contact = cast(Json, answer.get("Contact") or {})
    number = answer.get("InvoiceNumber") or answer.get("InvoiceID")
    to = contact.get("EmailAddress") or contact.get("Name") or "its contact"
    return f"Xero emailed invoice {number} to {to}."


def day(record: Json, key: str) -> str:
    """A day Xero gives as `<key>String` ("2026-10-31T00:00:00") or as `/Date(ms+0000)/`, as
    YYYY-MM-DD; empty when it gives none."""
    written = str(record.get(f"{key}String") or "")
    if written:
        return written[:10]
    found = re.fullmatch(r"/Date\((-?\d+)(?:[+-]\d{4})?\)/", str(record.get(key) or ""))
    if found is None:
        return str(record.get(key) or "")[:10]
    return datetime.fromtimestamp(int(found[1]) / 1000, UTC).date().isoformat()


def _contact(contact: Json) -> str:
    name = str(contact.get("Name") or contact.get("ContactID") or "")
    email = contact.get("EmailAddress")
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
