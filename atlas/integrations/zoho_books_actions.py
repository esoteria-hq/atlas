"""The Books Finance allowlist: customer records and guarded invoice/estimate drafts."""

from typing import Any, cast

from atlas.integrations.errors import ProviderError
from atlas.integrations.finance_catalogue import Catalogue, FinanceAction
from atlas.integrations.zoho_books_cards import customer, document, made
from atlas.integrations.zoho_books_steps import steps

type Json = dict[str, Any]
_ID: Json = {"type": "string", "pattern": "^[0-9]+$", "maxLength": 40}
_TEXT: Json = {"type": "string", "maxLength": 2000}
_DATE: Json = {"type": "string", "pattern": "^[0-9]{4}-[0-9]{2}-[0-9]{2}$"}


def object_schema(properties: Json, *required: str) -> Json:
    return {
        "type": "object",
        "properties": properties,
        "required": list(required),
        "additionalProperties": False,
    }


_MONEY = object_schema(
    {
        "amount_minor": {"type": "integer", "minimum": 0, "maximum": 10**12},
        "currency": {"type": "string", "pattern": "^[A-Z]{3}$"},
    },
    "amount_minor",
    "currency",
)
_LINE = object_schema(
    {
        "item_id": _ID,
        "description": _TEXT,
        "quantity": {"type": "integer", "minimum": 1, "maximum": 100000},
        "unit_price": _MONEY,
        "tax_id": _ID,
    },
    "item_id",
    "unit_price",
)
_LINES = {"type": "array", "items": _LINE, "minItems": 1, "maxItems": 100}
_PAGES: Json = {
    "page": {"type": "integer", "minimum": 1, "maximum": 10000},
    "per_page": {"type": "integer", "minimum": 1, "maximum": 200},
}
_CUSTOMER_FIELDS = {
    "name": {"type": "string", "minLength": 1, "maxLength": 200},
    "company_name": _TEXT,
    "email": _TEXT,
    "phone": _TEXT,
}
_HELD = (
    "status",
    "customer_id",
    "currency_code",
    "currency_id",
    "date",
    "due_date",
    "expiry_date",
    "line_items",
    "total",
    "last_modified_time",
    "discount",
    "is_inclusive_tax",
    "taxes",
)


def record(family: str, *, draft: bool = False, active: bool = False) -> Any:
    def answer(arguments: Json, result: Json) -> Json:
        value = cast(Json, result.get(family) or {})
        if not value:
            raise ProviderError("not_found", "Zoho Books did not return the requested record.")
        if family == "contact" and value.get("contact_type") != "customer":
            raise ProviderError("not_allowed", "Atlas uses only Zoho Books customer contacts.")
        if draft and value.get("status") != "draft":
            raise ProviderError("not_allowed", "Only existing Zoho Books drafts can be edited.")
        if active and value.get("status") != "active":
            raise ProviderError("not_allowed", "This Zoho Books customer is inactive.")
        return value

    return answer


def read(
    name: str, call: str, description: str, arguments: Json, *, answer: Any = None
) -> FinanceAction:
    return FinanceAction(
        name,
        "read",
        description,
        call,
        arguments=arguments,
        **({"answer": answer} if answer else {}),
    )


_READS = [
    read(
        "organization",
        "GET /organizations",
        "The connected Books organization and its currency.",
        object_schema({}),
        answer=record("organization"),
    ),
    read(
        "customers_list",
        "GET /contacts",
        "List customer contacts, one bounded page.",
        object_schema({**_PAGES, "contact_name": _TEXT, "email": _TEXT}),
    ),
    read(
        "customer_get",
        "GET /contacts/{customer_id}",
        "One customer contact.",
        object_schema({"customer_id": _ID}, "customer_id"),
        answer=record("contact"),
    ),
    read(
        "customer_active_get",
        "GET /contacts/{customer_id}",
        "Verify an active customer before a draft.",
        object_schema({"customer_id": _ID}, "customer_id"),
        answer=record("contact", active=True),
    ),
    read(
        "items_list",
        "GET /items",
        "List existing items for draft lines, one bounded page.",
        object_schema({**_PAGES, "name": _TEXT}),
    ),
    read(
        "currencies_list",
        "GET /settings/currencies",
        "Read supported organization currencies.",
        object_schema(_PAGES),
    ),
    read(
        "taxes_list",
        "GET /settings/taxes",
        "Read configured taxes; use their actual IDs.",
        object_schema({}),
    ),
]
_CHANGES = [
    FinanceAction(
        "customer_create",
        "change",
        "Create a customer after a Finance card.",
        "POST /contacts",
        arguments=object_schema(_CUSTOMER_FIELDS, "name"),
        guard="organization",
        holds=("organization_id", "currency_code"),
        card="Create Books customer {record}",
        shown=customer,
        made=made,
    ),
    FinanceAction(
        "customer_update",
        "change",
        "Update the specified customer's name and company.",
        "PUT /contacts/{customer_id}",
        arguments=object_schema(
            {"customer_id": _ID, "name": _CUSTOMER_FIELDS["name"], "company_name": _TEXT},
            "customer_id",
            "name",
        ),
        guard="customer_get",
        holds=(
            "status",
            "contact_name",
            "company_name",
            "email",
            "phone",
            "currency_code",
            "last_modified_time",
        ),
        card="Update Books customer {record}",
        shown=customer,
        made=made,
    ),
]
for _family in ("invoice", "estimate"):
    _id = f"{_family}_id"
    _plural = _family + "s"
    _READS.extend(
        (
            read(
                f"{_plural}_list",
                f"GET /{_plural}",
                f"List {_plural}, one bounded page.",
                object_schema({**_PAGES, "customer_id": _ID, "status": _TEXT}),
            ),
            read(
                f"{_family}_get",
                f"GET /{_plural}/{{{_id}}}",
                f"Read one {_family}.",
                object_schema({_id: _ID}, _id),
                answer=record(_family),
            ),
            read(
                f"{_family}_draft_get",
                f"GET /{_plural}/{{{_id}}}",
                f"Read an editable draft {_family}.",
                object_schema({_id: _ID}, _id),
                answer=record(_family, draft=True),
            ),
        )
    )
    _fields = {
        "lines": _LINES,
        "date": _DATE,
        "reference_number": _TEXT,
        "notes": _TEXT,
        "terms": _TEXT,
        "due_date" if _family == "invoice" else "expiry_date": _DATE,
    }
    _CHANGES.extend(
        (
            FinanceAction(
                f"{_family}_create",
                "change",
                f"Create a {_family} draft; it is not sent.",
                f"POST /{_plural}",
                arguments=object_schema({"customer_id": _ID, **_fields}, "customer_id", "lines"),
                guard="customer_active_get",
                holds=(
                    "status",
                    "currency_code",
                    "currency_id",
                    "contact_name",
                    "last_modified_time",
                ),
                card=f"Create Books {_family} draft for {{record}}",
                shown=document,
                made=made,
            ),
            FinanceAction(
                f"{_family}_update_draft",
                "change",
                f"Replace specified draft {_family} lines.",
                f"PUT /{_plural}/{{{_id}}}",
                arguments=object_schema({_id: _ID, **_fields}, _id, "lines"),
                guard=f"{_family}_draft_get",
                holds=_HELD,
                card=f"Update Books {_family} draft for {{record}}",
                shown=document,
                made=made,
            ),
        )
    )

CATALOGUE = Catalogue("zoho_books", tuple(_READS + _CHANGES))
STEPS = steps()
