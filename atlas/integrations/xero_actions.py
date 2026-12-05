"""Atlas's catalogue of Xero's accounting API, the allow-list (`.scratch/finance-connections/
catalogue.md`, Xero): what the rep may read (the organisation, contacts, sales invoices and whether
they're paid, an invoice's payments, the profit and loss report and a contact's aged receivables)
and the changes each made on a Finance card (a contact made, a sales invoice made, an invoice
emailed). Paths are under `https://api.xero.com/api.xro/2.0`, in the organisation the connection is.

Never in it: payments made or allocated, batch payments, bank transfers, bank transactions,
overpayments and prepayments (each records money moving), voiding or deleting an invoice, credit
notes, quotes, purchase orders, manual journals and any update.

Atlas's arguments name ids as `<record>_id` and money as `{amount_minor, currency}`; Xero's are its
own (`ContactIDs`, a line's `UnitAmount` in whole units). A contact's balances and a report's
amounts carry no currency, so their reads first read the organisation's base currency, which they
are in (`BaseCurrency` on the answer). What each change's card shows, and the words once it is
made, are in `xero_cards`.
"""

import re
from collections.abc import Callable
from typing import Any, cast
from urllib.parse import quote

from atlas.integrations import money
from atlas.integrations import xero_cards as cards
from atlas.integrations.errors import ProviderError
from atlas.integrations.finance_api import Request, Send, Steps, request_of
from atlas.integrations.finance_catalogue import Catalogue, FinanceAction

type Json = dict[str, Any]

ORGANISATION = "GET /Organisation"
_MONEY = {
    "type": "object",
    "description": "In the currency's minor units: $50.00 is {amount_minor: 5000, currency: USD}.",
    "properties": {"amount_minor": {"type": "integer"}, "currency": {"type": "string"}},
    "required": ["amount_minor", "currency"],
}
_DATE = {"type": "string", "description": "A day, YYYY-MM-DD."}
_ID = {"type": "string"}
_STATUSES = ["DRAFT", "SUBMITTED", "AUTHORISED", "PAID", "VOIDED"]
_GUID = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")


def _object(properties: Json, *required: str) -> Json:
    return {"type": "object", "properties": properties, "required": list(required)}


def _first(kind: str) -> Callable[[Json, Json], Json]:
    """How a read of one record is read: the one record Xero lists under `kind`, with the
    organisation's base currency where the read added it."""

    def read(arguments: Json, answer: Json) -> Json:
        found = cast(list[Json], answer.get(kind) or [])
        base = {"BaseCurrency": answer["BaseCurrency"]} if "BaseCurrency" in answer else {}
        return {**found[0], **base} if found else {}

    return read


def _in_base_currency(call: str) -> Steps:
    """A read whose amounts are in the organisation's base currency: the organisation's, then the
    read, its answer given the base currency."""

    async def steps(send: Send, arguments: Json) -> Json:
        organisations = await send(Request("GET", "/Organisation", {}, ORGANISATION))
        found = cast(list[Json], organisations.get("Organisations") or [{}])
        answer = await send(request_of(call, arguments))
        return {**answer, "BaseCurrency": found[0].get("BaseCurrency")}

    return steps


def _organisation(arguments: Json, answer: Json) -> Json:
    found = cast(list[Json], answer.get("Organisations") or [])
    return found[0] if found else {}


def _named_like(arguments: Json) -> Json:
    """A new contact's guard: the contacts already named so."""
    return {"query": arguments["name"]}


def _contacts_query(arguments: Json) -> Json:
    return {"searchTerm": arguments["query"]}


def _invoices_query(arguments: Json) -> Json:
    """Sales invoices only (Xero's `ACCREC`), newest first."""
    statuses = cast(list[str], arguments.get("statuses") or [])
    return {
        "where": 'Type=="ACCREC"',
        "ContactIDs": arguments.get("contact_id"),
        "Statuses": ",".join(statuses) or None,
        "SearchTerm": arguments.get("search"),
        "order": "Date DESC",
        "page": int(arguments.get("page") or 1),
    }


def _payments_query(arguments: Json) -> Json:
    """Payments, of one invoice when named: its id goes into Xero's filter, so it must be an id."""
    invoice = arguments.get("invoice_id")
    if not invoice:
        return {"order": "Date DESC", "page": 1}
    if not _GUID.fullmatch(str(invoice)):
        raise ProviderError("not_found", f"{invoice} isn't a Xero invoice id.")
    return {"where": f'Invoice.InvoiceID=guid("{invoice}")'}


def _profit_and_loss(arguments: Json) -> Json:
    return {
        "fromDate": arguments.get("from_date"),
        "toDate": arguments.get("to_date"),
        "periods": arguments.get("periods"),
        "timeframe": arguments.get("timeframe"),
    }


def _aged_receivables(arguments: Json) -> Json:
    return {"contactID": arguments["contact_id"], "date": arguments.get("date")}


def _contact_body(arguments: Json) -> Json:
    email, phone = arguments.get("email"), arguments.get("phone")
    contact = {
        "Name": arguments["name"],
        "EmailAddress": email,
        "Phones": [{"PhoneType": "DEFAULT", "PhoneNumber": phone}] if phone else None,
    }
    return {"Contacts": [{k: v for k, v in contact.items() if v is not None}]}


def _invoice_body(arguments: Json) -> Json:
    """A new sales invoice as Xero takes it: each line's unit amount in whole units of the lines'
    currency, a draft unless `approve` (an approved one can be emailed)."""
    lines: list[Json] = []
    currency = ""
    for line in cast(list[Json], arguments["lines"]):
        price = cast(Json, line["unit_amount"])
        currency = currency or str(price["currency"]).upper()
        item = {
            "Description": line["description"],
            "Quantity": line["quantity"],
            "UnitAmount": float(money.as_major(int(price["amount_minor"]), str(price["currency"]))),
            "AccountCode": line.get("account_code"),
        }
        lines.append({k: v for k, v in item.items() if v is not None})
    invoice = {
        "Type": "ACCREC",
        "Contact": {"ContactID": arguments["contact_id"]},
        "LineItems": lines,
        "CurrencyCode": currency or None,
        "DueDate": arguments.get("due_date"),
        "Reference": arguments.get("reference"),
        "Status": "AUTHORISED" if arguments.get("approve") else "DRAFT",
    }
    return {"Invoices": [{k: v for k, v in invoice.items() if v is not None}]}


async def _email_invoice(send: Send, arguments: Json) -> Json:
    """The invoice emailed to its contact: read first, so the outcome can name it and where it
    went, as Xero's send answers nothing."""
    invoice_id = arguments["invoice_id"]
    path = f"/Invoices/{quote(str(invoice_id), safe='')}"
    read = await send(Request("GET", path, {}, "GET /Invoices/{invoice_id}"))
    await send(Request("POST", f"{path}/Email", {}, "POST /Invoices/{invoice_id}/Email"))
    return read


def _read(name: str, call: str, scope: str, description: str, **more: Any) -> FinanceAction:
    return FinanceAction(
        name=name, kind="read", description=description, call=call, scopes=(scope,), **more
    )


def _change(name: str, call: str, scope: str, description: str, **more: Any) -> FinanceAction:
    return FinanceAction(
        name=name, kind="change", description=description, call=call, scopes=(scope,), **more
    )


_LINE = _object(
    {
        "description": {"type": "string"},
        "quantity": {"type": "number"},
        "unit_amount": {**_MONEY, "description": "Its price each."},
        "account_code": {"type": "string",
                         "description": "The sales account, such as 200. Needed to approve it."},
    },
    "description", "quantity", "unit_amount",
)  # fmt: skip

_READS = (
    _read("organisation", ORGANISATION, "accounting.settings.read",
          "The Xero organisation: its name, legal name, base currency and country.",
          answer=_organisation),
    _read("contacts_search", "GET /Contacts", "accounting.contacts",
          "Xero contacts whose name, email or number has these words: id, name, email, status"
          " and what they owe.",
          arguments=_object({"query": {"type": "string"}}, "query"),
          server_arguments=_contacts_query),
    _read("contact_get", "GET /Contacts/{contact_id}", "accounting.contacts",
          "One Xero contact, with what they owe and what is overdue.",
          arguments=_object({"contact_id": _ID}, "contact_id"), answer=_first("Contacts")),
    _read("invoices_list", "GET /Invoices", "accounting.invoices",
          "Sales invoices, newest first, of a contact or all, by status or words in their number"
          " or reference: total, amount due and paid, due date, status and whether sent."
          " \"Has Acme paid?\"",
          arguments=_object({"contact_id": _ID,
                             "statuses": {"type": "array", "items": {"enum": _STATUSES}},
                             "search": {"type": "string"},
                             "page": {"type": "integer", "description": "1 first; 100 a page."}}),
          server_arguments=_invoices_query),
    _read("invoice_get", "GET /Invoices/{invoice_id}", "accounting.invoices",
          "One invoice with its lines and contact: status, total, amount due and paid, due date"
          " and whether it was sent.",
          arguments=_object({"invoice_id": _ID}, "invoice_id"), answer=_first("Invoices")),
    _read("payments_list", "GET /Payments", "accounting.payments.read",
          "Payments received, newest first, or those on one invoice: amount, date and status.",
          arguments=_object({"invoice_id": _ID}), server_arguments=_payments_query),
    _read("report_profit_and_loss", "GET /Reports/ProfitAndLoss",
          "accounting.reports.profitandloss.read",
          "The profit and loss report between two days, or over several periods.",
          arguments=_object({"from_date": _DATE, "to_date": _DATE,
                             "periods": {"type": "integer", "description": "Periods to compare."},
                             "timeframe": {"enum": ["MONTH", "QUARTER", "YEAR"]}}),
          server_arguments=_profit_and_loss),
    _read("report_aged_receivables", "GET /Reports/AgedReceivablesByContact",
          "accounting.reports.aged.read",
          "What one contact owes, by how overdue, as of a day (default today). Xero has no"
          " organisation-wide one.",
          arguments=_object({"contact_id": _ID, "date": _DATE}, "contact_id"),
          server_arguments=_aged_receivables),
)  # fmt: skip

_CHANGES = (
    _change("contact_create", "PUT /Contacts", "accounting.contacts",
            "Make a Xero contact. Its name must be one no active contact has.",
            arguments=_object({"name": {"type": "string"}, "email": {"type": "string"},
                               "phone": {"type": "string"}}, "name"),
            server_arguments=_contact_body, answer=_first("Contacts"),
            guard="contacts_search", guard_arguments=_named_like,
            card="Make the Xero contact {record}", shown=cards.contact_create,
            made=cards.contact_made),
    _change("invoice_create", "PUT /Invoices", "accounting.invoices",
            "Make a sales invoice for a contact, its lines each with a quantity and price. It is a"
            " draft unless `approve`; only an approved one can be emailed, on its own card.",
            arguments=_object({"contact_id": _ID, "lines": {"type": "array", "items": _LINE},
                               "due_date": _DATE, "reference": {"type": "string"},
                               "approve": {"type": "boolean"}},
                              "contact_id", "lines"),
            server_arguments=_invoice_body, answer=_first("Invoices"),
            guard="contact_get", card="Make an invoice for {record}", shown=cards.invoice_create,
            holds=("ContactStatus", "UpdatedDateUTC"), made=cards.invoice_made),
    _change("invoice_email", "POST /Invoices/{invoice_id}/Email", "accounting.invoices",
            "Email an approved sales invoice to its contact, from the Xero user who connected it.",
            arguments=_object({"invoice_id": _ID}, "invoice_id"), answer=_first("Invoices"),
            guard="invoice_get", card="Email invoice {record}", shown=cards.invoice_email,
            holds=("Status", "AmountDue", "SentToContact", "UpdatedDateUTC"),
            made=cards.invoice_emailed),
)  # fmt: skip

CATALOGUE = Catalogue(provider="xero", actions=(*_READS, *_CHANGES))

STEPS: dict[str, Steps] = {
    "contacts_search": _in_base_currency("GET /Contacts"),
    "contact_get": _in_base_currency("GET /Contacts/{contact_id}"),
    "report_profit_and_loss": _in_base_currency("GET /Reports/ProfitAndLoss"),
    "report_aged_receivables": _in_base_currency("GET /Reports/AgedReceivablesByContact"),
    "invoice_email": _email_invoice,
}
