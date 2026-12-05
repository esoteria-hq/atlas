"""Atlas's catalogue of QuickBooks Online's accounting API, the allow-list
(`.scratch/finance-connections/catalogue.md`, QuickBooks Online): what the rep may read (the
company, customers, invoices and whether they're paid, a payment, items, the profit and loss and
aged receivables reports) and the changes each made on a Finance card (a customer made, an invoice
made, an invoice emailed). Paths are under the company's own address (`/v3/company/<realmId>`).

Never in it: QuickBooks Payments (charges, refunds, eChecks: it moves money), payments, bill
payments, transfers, deposits, purchases, refund or sales receipts, journal entries, sending
anything but an invoice, and any update or delete.

Atlas's arguments name ids as `<record>_id` and money as `{amount_minor, currency}`; QuickBooks'
are its own (`CustomerRef`, a line's `UnitPrice` in whole units). Searches are QuickBooks' query
language, each value quoted with its `'` escaped. What each change's card shows, and the words
once it is made, are in `quickbooks_cards`.
"""

from collections.abc import Callable
from typing import Any, cast

from atlas.integrations import money
from atlas.integrations import quickbooks_cards as cards
from atlas.integrations.finance_api import Request, Send, Steps
from atlas.integrations.finance_catalogue import Catalogue, FinanceAction

type Json = dict[str, Any]

QUERY = "GET /query"
_MONEY = {
    "type": "object",
    "description": "In the currency's minor units: $50.00 is {amount_minor: 5000, currency: USD}.",
    "properties": {"amount_minor": {"type": "integer"}, "currency": {"type": "string"}},
    "required": ["amount_minor", "currency"],
}
_DATE = {"type": "string", "description": "A day, YYYY-MM-DD."}
_ID = {"type": "string"}
# The most rows a search asks QuickBooks for (it gives at most 1000).
_MOST = 100


def _object(properties: Json, *required: str) -> Json:
    return {"type": "object", "properties": properties, "required": list(required)}


def quoted(text: object) -> str:
    """`text` as a value in QuickBooks' query language: in quotes, its `'` escaped."""
    return "'" + str(text).replace("\\", "").replace("'", "\\'") + "'"


def _select(entity: str, *where: str, order: str = "", start: int = 1) -> str:
    condition = f" WHERE {' AND '.join(where)}" if where else ""
    ordered = f" ORDERBY {order}" if order else ""
    from_row = f" STARTPOSITION {start}" if start > 1 else ""
    return f"SELECT * FROM {entity}{condition}{ordered}{from_row} MAXRESULTS {_MOST}"


def _rows(entity: str) -> Callable[[Json, Json], Json]:
    """How a query's answer is read: its rows of `entity`, none when QuickBooks found none."""

    def read(arguments: Json, answer: Json) -> Json:
        found = cast(Json, answer.get("QueryResponse") or {})
        return {entity: found.get(entity) or []}

    return read


def _record(entity: str) -> Callable[[Json, Json], Json]:
    """How a read of one record is read: the record itself."""

    def read(arguments: Json, answer: Json) -> Json:
        return cast(Json, answer.get(entity) or {})

    return read


def _company_query(arguments: Json) -> Json:
    return {"query": "SELECT * FROM CompanyInfo"}


def _company(arguments: Json, answer: Json) -> Json:
    found = cast(Json, answer.get("QueryResponse") or {})
    companies = cast(list[Json], found.get("CompanyInfo") or [])
    return companies[0] if companies else {}


def _customers_query(arguments: Json) -> Json:
    name = quoted(f"%{arguments['name']}%")
    return {"query": _select("Customer", "Active = true", f"DisplayName LIKE {name}")}


def _invoices_query(arguments: Json) -> Json:
    where: list[str] = []
    if arguments.get("customer_id"):
        where.append(f"CustomerRef = {quoted(arguments['customer_id'])}")
    if arguments.get("unpaid_only"):
        where.append("Balance > '0'")
    start = int(arguments.get("start_position") or 1)
    return {"query": _select("Invoice", *where, order="TxnDate DESC", start=start)}


async def _items_search(send: Send, arguments: Json) -> Json:
    """Items by name, with the company's home currency (`CurrencyRef`), which items' prices are
    in but don't name."""
    where = ["Active = true"]
    if name := arguments.get("name"):
        where.append(f"Name LIKE {quoted(f'%{name}%')}")
    found = await send(Request("GET", "/query", {"query": _select("Item", *where)}, QUERY))
    preferences = await send(Request("GET", "/preferences", {}, "GET /preferences"))
    prefs = cast(Json, cast(Json, preferences.get("Preferences") or {}).get("CurrencyPrefs") or {})
    home = cast(Json, prefs.get("HomeCurrency") or {}).get("value")
    rows = cast(list[Json], cast(Json, found.get("QueryResponse") or {}).get("Item") or [])
    return {"Item": rows, **({"CurrencyRef": {"value": home}} if home else {})}


def _profit_and_loss(arguments: Json) -> Json:
    return {
        "start_date": arguments.get("start_date"),
        "end_date": arguments.get("end_date"),
        "customer": arguments.get("customer_id"),
    }


def _customer_body(arguments: Json) -> Json:
    """A new customer as QuickBooks takes it: its DisplayName unique across customers, vendors
    and employees."""
    email, phone = arguments.get("email"), arguments.get("phone")
    return {
        "DisplayName": arguments["name"],
        "CompanyName": arguments.get("company_name"),
        "PrimaryEmailAddr": {"Address": email} if email else None,
        "PrimaryPhone": {"FreeFormNumber": phone} if phone else None,
    }


def _invoice_body(arguments: Json) -> Json:
    """A new invoice as QuickBooks takes it: each line an item sold, its Amount the quantity
    times the unit price, in whole units of the price's currency (a line without an item would
    be a note, its amount ignored)."""
    lines: list[Json] = []
    for line in cast(list[Json], arguments["lines"]):
        price = cast(Json, line["unit_price"])
        quantity = line.get("quantity") or 1
        currency = str(price["currency"])
        total = round(int(price["amount_minor"]) * quantity)
        detail = {
            "ItemRef": {"value": str(line["item_id"])},
            "Qty": quantity,
            "UnitPrice": float(money.as_major(int(price["amount_minor"]), currency)),
        }
        lines.append(
            {
                "Amount": float(money.as_major(total, currency)),
                "DetailType": "SalesItemLineDetail",
                "Description": line.get("description"),
                "SalesItemLineDetail": detail,
            }
        )
    email = arguments.get("bill_email")
    return {
        "CustomerRef": {"value": str(arguments["customer_id"])},
        "Line": lines,
        "DueDate": arguments.get("due_date"),
        "BillEmail": {"Address": email} if email else None,
    }


def _send_to(arguments: Json) -> Json:
    return {"invoice_id": arguments["invoice_id"], "sendTo": arguments.get("to")}


def _read(name: str, call: str, description: str, **more: Any) -> FinanceAction:
    return FinanceAction(
        name=name,
        kind="read",
        description=description,
        call=call,
        scopes=("com.intuit.quickbooks.accounting",),
        **more,
    )


def _change(name: str, call: str, description: str, **more: Any) -> FinanceAction:
    return FinanceAction(
        name=name,
        kind="change",
        description=description,
        call=call,
        scopes=("com.intuit.quickbooks.accounting",),
        **more,
    )


_LINE = _object(
    {
        "item_id": {"type": "string", "description": "The QuickBooks item sold (items_search)."},
        "description": {"type": "string"},
        "quantity": {"type": "number", "description": "Default 1."},
        "unit_price": {**_MONEY, "description": "Its price each."},
    },
    "item_id", "unit_price",
)  # fmt: skip

_READS = (
    _read("company", QUERY, "The QuickBooks company: its name, legal name, address and country.",
          server_arguments=_company_query, answer=_company),
    _read("customers_search", QUERY,
          "Active QuickBooks customers whose name has these words: id, name, email, balance.",
          arguments=_object({"name": {"type": "string"}}, "name"),
          server_arguments=_customers_query, answer=_rows("Customer")),
    _read("customer_get", "GET /customer/{customer_id}", "One QuickBooks customer.",
          arguments=_object({"customer_id": _ID}, "customer_id"), answer=_record("Customer")),
    _read("invoices_list", QUERY,
          "Invoices, newest first, of a customer or all, or only those not fully paid: number,"
          " total, balance still owed, due date and whether emailed. \"Has Acme paid?\"",
          arguments=_object({"customer_id": _ID, "unpaid_only": {"type": "boolean"},
                             "start_position": {"type": "integer", "description":
                                                "The row to start from, 1 first; 100 a page."}}),
          server_arguments=_invoices_query, answer=_rows("Invoice")),
    _read("invoice_get", "GET /invoice/{invoice_id}",
          "One invoice with its lines: total, balance owed, due date, email status, bill email.",
          arguments=_object({"invoice_id": _ID}, "invoice_id"), answer=_record("Invoice")),
    _read("payment_get", "GET /payment/{payment_id}",
          "One payment a customer made: amount, date and the invoices it paid.",
          arguments=_object({"payment_id": _ID}, "payment_id"), answer=_record("Payment")),
    _read("items_search", QUERY,
          "Active items (products and services) by name, or all: id, name and price. An invoice's"
          " lines each name one.",
          arguments=_object({"name": {"type": "string"}})),
    _read("report_profit_and_loss", "GET /reports/ProfitAndLoss",
          "The profit and loss report between two days, for the company or one customer.",
          arguments=_object({"start_date": _DATE, "end_date": _DATE, "customer_id": _ID}),
          server_arguments=_profit_and_loss),
    _read("report_aged_receivables", "GET /reports/AgedReceivables",
          "Who owes the company what, by how overdue, as of a day (default today).",
          arguments=_object({"report_date": _DATE})),
)  # fmt: skip

_CHANGES = (
    _change("customer_create", "POST /customer",
            "Make a QuickBooks customer. Its name must be one no customer, vendor or employee"
            " has.",
            arguments=_object({"name": {"type": "string"}, "email": {"type": "string"},
                               "company_name": {"type": "string"}, "phone": {"type": "string"}},
                              "name"),
            server_arguments=_customer_body, answer=_record("Customer"),
            guard="customers_search", card="Make the QuickBooks customer {record}",
            shown=cards.customer_create, made=cards.customer_made),
    _change("invoice_create", "POST /invoice",
            "Make an invoice for a customer, each line an item (items_search) with its quantity"
            " and price. It isn't emailed: email it on its own card.",
            arguments=_object({"customer_id": _ID, "lines": {"type": "array", "items": _LINE},
                               "due_date": _DATE,
                               "bill_email": {"type": "string",
                                              "description": "Where it is emailed later."}},
                              "customer_id", "lines"),
            server_arguments=_invoice_body, answer=_record("Invoice"),
            guard="customer_get", card="Make an invoice for {record}",
            shown=cards.invoice_create, holds=("Active", "SyncToken"), made=cards.invoice_made),
    _change("invoice_email", "POST /invoice/{invoice_id}/send",
            "Email an invoice to its customer: to its bill email, or `to`.",
            arguments=_object({"invoice_id": _ID, "to": {"type": "string"}}, "invoice_id"),
            server_arguments=_send_to, answer=_record("Invoice"),
            guard="invoice_get", card="Email invoice {record}", shown=cards.invoice_email,
            holds=("SyncToken", "Balance", "EmailStatus"), made=cards.invoice_emailed),
)  # fmt: skip

CATALOGUE = Catalogue(provider="quickbooks", actions=(*_READS, *_CHANGES))

STEPS: dict[str, Steps] = {"items_search": _items_search}
