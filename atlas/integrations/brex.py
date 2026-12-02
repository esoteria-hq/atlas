"""Brex, through its own MCP server, signing in as the rep (`finance_mcp`): Atlas's catalogue of
Brex's tools, the allow-list (`.scratch/finance-connections/catalogue.md`, Brex), and who signed
in (`get_user_myself`, keyed by the Brex user's id).

Brex publishes its tools' names and the capability each needs, but no argument schemas and no
tool-to-scope map: every argument here is Atlas's own, named as Brex's matching REST endpoint names
it (a card expense's dates are `purchased_at_start` and `purchased_at_end`), and each action's
scope is the REST scope of that endpoint. Ticket 14's live test checks both against a signed-in
`tools/list`. Brex's amounts are minor units with a currency (`{"amount": 1250, "currency":
"USD"}`), as its REST API writes money.

Each change is to one card expense: its Finance card shows the expense as `get_expense_by_id`
reads it (merchant, amount, date) with what the change replaces, and the change is made only while
that still stands.
"""

from typing import Any, cast

import httpx

from atlas.integrations import money
from atlas.integrations.errors import ProviderError
from atlas.integrations.finance_catalogue import Catalogue, FinanceAction, Shown
from atlas.integrations.finance_mcp import FinanceMcp
from atlas.integrations.json_shapes import json_object
from atlas.integrations.mcp_sign_in import McpServer
from atlas.integrations.oauth import Account, OAuthApp, OAuthError

type Json = dict[str, Any]

MCP_URL = "https://api.brex.com/mcp"
# What every Brex user token comes with: who signed in, and a refresh token.
_SIGN_IN_SCOPES = ("openid", "offline_access", "email")

_DATE = {"type": "string", "description": "A day, YYYY-MM-DD."}
_CURSOR = {"type": "string", "description": "The next_cursor of the page before."}
_EXPENSE_ID = {"type": "string", "description": "The card expense's id."}


def _object(properties: Json, *required: str) -> Json:
    return {"type": "object", "properties": properties, "required": list(required)}


def _expense(current: Json) -> tuple[str, tuple[tuple[str, str], ...], Json | None]:
    """A card expense as its card shows it: in a few words, its lines, and its amount."""
    merchant = json_object(current.get("merchant"))
    named = str(merchant.get("raw_descriptor") or merchant.get("name") or "a merchant")
    amount = json_object(current.get("purchased_amount")) or None
    shown = str(amount["display"]) if amount and "display" in amount else ""
    day = str(current.get("purchased_at") or "")[:10]
    record = ", ".join(part for part in (named, " on ".join(p for p in (shown, day) if p)) if part)
    lines = (("Merchant", named), ("Amount", shown), ("Date", day))
    return record, tuple(line for line in lines if line[1]), amount


def _people(attendees: object) -> str:
    listed = cast(list[object], attendees) if isinstance(attendees, list) else []
    named = [
        str(each.get("name") or each.get("email") or each.get("user_id") or "")
        for each in map(json_object, listed)
    ]
    return ", ".join(name for name in named if name) or "None"


def _memo_shown(arguments: Json, current: Json) -> Shown:
    record, lines, amount = _expense(current)
    memo = (
        ("Memo now", current.get("memo") or "None"),
        ("New memo", arguments.get("memo") or "None"),
    )
    return Shown(record, (*lines, *memo), amount)


def _attendees_shown(arguments: Json, current: Json) -> Shown:
    record, lines, amount = _expense(current)
    people = (
        ("Attendees now", _people(current.get("attendees"))),
        ("New attendees", _people(arguments.get("attendees"))),
    )
    return Shown(record, (*lines, *people), amount)


def _receipts_shown(arguments: Json, current: Json) -> Shown:
    record, lines, amount = _expense(current)
    receipts = current.get("receipts")
    attached = len(cast(list[object], receipts)) if isinstance(receipts, list) else 0
    adding = (("Receipts now", str(attached)), ("Adding", ", ".join(arguments.get("urls") or [])))
    return Shown(record, (*lines, *adding), amount)


def _expenses_list_arguments(arguments: Json) -> Json:
    renamed = {"from_date": "purchased_at_start", "to_date": "purchased_at_end"}
    return {renamed.get(name, name): value for name, value in arguments.items()}


CATALOGUE = Catalogue(
    provider="brex",
    actions=(
        FinanceAction(
            name="me",
            kind="read",
            description="Who the user is in Brex: their name, email and status.",
            call="get_user_myself",
            scopes=("users.readonly",),
        ),
        FinanceAction(
            name="expenses_list",
            kind="read",
            description=(
                "The user's card expenses (an admin's or bookkeeper's: the company's), newest"
                " first: merchant, amount, date, memo, status and receipts."
            ),
            call="list_expenses",
            arguments=_object(
                {
                    "from_date": _DATE,
                    "to_date": _DATE,
                    "missing": {
                        "type": "string",
                        "enum": ["receipt", "memo"],
                        "description": "Only expenses still missing a receipt or a memo.",
                    },
                    "merchant": {"type": "string", "description": "Words in the merchant."},
                    "cursor": _CURSOR,
                    "limit": {"type": "integer", "description": "At most this many, up to 100."},
                }
            ),
            server_arguments=_expenses_list_arguments,
            scopes=("expenses.card.readonly",),
        ),
        FinanceAction(
            name="expense_get",
            kind="read",
            description="One card expense: its memo, attendees, receipts, amount and merchant.",
            call="get_expense_by_id",
            arguments=_object({"expense_id": _EXPENSE_ID}, "expense_id"),
            scopes=("expenses.card.readonly",),
        ),
        FinanceAction(
            name="cards_list",
            kind="read",
            description="The user's Brex cards: name, last four digits, status and limit.",
            call="list_cards",
            scopes=("cards.readonly",),
        ),
        FinanceAction(
            name="card_get",
            kind="read",
            description="One Brex card.",
            call="get_card_by_id",
            arguments=_object({"card_id": {"type": "string"}}, "card_id"),
            scopes=("cards.readonly",),
        ),
        FinanceAction(
            name="limits_list",
            kind="read",
            description="The user's spend limits and what remains on each.",
            call="list_my_limits",
            scopes=("budgets.readonly",),
        ),
        FinanceAction(
            name="expense_policy",
            kind="read",
            description="The company's expense policy.",
            call="get_expense_policy",
            scopes=("expenses.card.readonly",),
        ),
        FinanceAction(
            name="expense_categories",
            kind="read",
            description="The expense categories the company uses.",
            call="list_expense_categories",
            scopes=("expenses.card.readonly",),
        ),
        FinanceAction(
            name="reimbursement_payout_date",
            kind="read",
            description="When the user's next reimbursement is paid out.",
            call="get_reimbursement_payout_date",
            scopes=("expenses.card.readonly",),
        ),
        FinanceAction(
            name="users_search",
            kind="read",
            description="Brex users by name or email, such as to name attendees.",
            call="list_users_by_name_or_email",
            arguments=_object({"query": {"type": "string"}}, "query"),
            scopes=("users.readonly",),
        ),
        FinanceAction(
            name="trips_list",
            kind="read",
            description="The user's trips booked in Brex Travel.",
            call="list_trips",
            scopes=("travel.trips.readonly",),
        ),
        FinanceAction(
            name="bookings_list",
            kind="read",
            description="The bookings of a trip: flights, hotels, cars.",
            call="list_bookings",
            arguments=_object({"trip_id": {"type": "string"}}),
            scopes=("travel.trips.readonly",),
        ),
        FinanceAction(
            name="accounts_list",
            kind="read",
            description="The company's Brex business accounts and balances (admins only).",
            call="list_business_accounts",
            scopes=("accounts.cash.readonly",),
        ),
        FinanceAction(
            name="banking_transactions_list",
            kind="read",
            description="A business account's transactions (admins only).",
            call="list_banking_transactions",
            arguments=_object(
                {
                    "account_id": {"type": "string"},
                    "from_date": _DATE,
                    "to_date": _DATE,
                    "cursor": _CURSOR,
                },
                "account_id",
            ),
            scopes=("accounts.cash.readonly",),
        ),
        FinanceAction(
            name="memo_set",
            kind="change",
            description="Set or clear the memo on one of the user's card expenses.",
            call="update_expense_memo",
            arguments=_object(
                {"expense_id": _EXPENSE_ID, "memo": {"type": ["string", "null"]}},
                "expense_id",
            ),
            guard="expense_get",
            card="Set the memo on {record}",
            shown=_memo_shown,
            holds=("memo",),
            scopes=("expenses.card",),
        ),
        FinanceAction(
            name="attendees_set",
            kind="change",
            description="Replace the attendees of one of the user's card expenses.",
            call="replace_attendees_for_card_expense",
            arguments=_object(
                {
                    "expense_id": _EXPENSE_ID,
                    "attendees": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "user_id": {"type": "string"},
                                "name": {"type": "string"},
                                "email": {"type": "string"},
                            },
                        },
                    },
                },
                "expense_id",
                "attendees",
            ),
            guard="expense_get",
            card="Replace the attendees of {record}",
            shown=_attendees_shown,
            holds=("attendees",),
            scopes=("expenses.card",),
        ),
        FinanceAction(
            name="receipt_from_url",
            kind="change",
            description=(
                "Attach receipts to one of the user's card expenses: Brex downloads each https"
                " address itself, so it must be reachable from Brex."
            ),
            call="upload_card_expense_receipt_from_urls",
            arguments=_object(
                {"expense_id": _EXPENSE_ID, "urls": {"type": "array", "items": {"type": "string"}}},
                "expense_id",
                "urls",
            ),
            guard="expense_get",
            card="Attach receipts to {record}",
            shown=_receipts_shown,
            scopes=("expenses.card",),
        ),
    ),
)


async def _who(brex: FinanceMcp, http: httpx.AsyncClient, access_token: str) -> Account:
    """Who signed in: the Brex user, keyed by their id. Raises OAuthError."""
    try:
        answer = await brex.call(http, access_token, "me", {})
    except (ProviderError, httpx.HTTPError) as error:
        raise OAuthError("profile_failed", str(error)) from error
    user = json_object(answer.get("user")) or answer
    user_id, email = str(user.get("id") or ""), str(user.get("email") or "")
    if not (user_id and email):
        raise OAuthError("no_account", "Brex didn't say who signed in.")
    named = " ".join(str(user.get(part) or "") for part in ("first_name", "last_name")).strip()
    return Account(email.lower(), named, member=user_id)


BREX = FinanceMcp(
    server=McpServer(
        provider="brex",
        name="Brex",
        resource=MCP_URL,
        issuer="https://api.brex.com",
        scopes=(*_SIGN_IN_SCOPES, *CATALOGUE.scopes),
    ),
    catalogue=CATALOGUE,
    who=_who,
    money=money.in_minor_units,
)


def brex_app() -> OAuthApp:
    """Brex's sign-in as the providers list holds it."""
    return BREX.app()
