"""Ramp, through its own MCP server, signing in as the rep (`finance_mcp`): Atlas's catalogue of
Ramp's tools, the allow-list (`.scratch/finance-connections/catalogue.md`, Ramp), and who signed in
(`ramp_get_simplified_user_detail`, keyed by the Ramp user's id).

Ramp publishes its tools' arguments (`api.ramp.com/v1/public/agent-tools/spec/`): each argument
here is Atlas's own name, sent as Ramp names it (`transaction_id` as `transaction_uuid`, or `id`),
and each action's scope is the spec's. Every call carries the `rationale` Ramp's audit trail asks
for; every answer's `external_agent_messages` and `agent_nps_invitation`, meant for Ramp's own
agents, are dropped. Ramp writes money in whole units: a transaction's `amount_cents` or a
reimbursement's `amount`, each beside its `currency`, are shown as Atlas's money, and Atlas's
`{amount_minor, currency}` goes to Ramp as a decimal string.

Ramp registers only a return address it has allowlisted, and its authorize address carries
`auth_level=auto`, which the MCP sign-in keeps; Ramp is switched off (`config.FINANCE_SWITCHES`)
until it has allowlisted Atlas's.

Each change is the rep's own: a transaction's memo, attendees, trip, no-receipt reason or a
comment; a reimbursement drafted from a receipt, edited, commented on or submitted; a card locked
or unlocked; a new trip. Its Finance card shows the record as its guard reads it now, and the
change is made only while what the card holds still stands. Nothing for bills or funds, and
nothing that moves money, is here. Ramp's Agent Card credential tool (`AGENT_CARD_CREDENTIALS`) is
never an action, so no finance tool can call it: a purchase on a Ramp Agent Card calls it from here
alone (`agent_card`, once the rep approved the purchase card), and its answer goes straight into a
`OneTimeCard` in memory, never a tool's output, a payload, a log line or an error's words
(docs/adr/2026-10-12-card-numbers-go-from-the-server-to-the-checkout-never-to-the-model.md).
"""

from collections.abc import Callable
from dataclasses import replace
from typing import Any, cast

import httpx

from atlas.integrations import mcp, money
from atlas.integrations.cloud_computer_checkout import BillingAddress, OneTimeCard
from atlas.integrations.errors import ProviderError
from atlas.integrations.finance_catalogue import Catalogue, FinanceAction, Shown
from atlas.integrations.finance_mcp import FinanceMcp
from atlas.integrations.json_shapes import json_object
from atlas.integrations.mcp_sign_in import McpServer
from atlas.integrations.oauth import Account, OAuthApp, OAuthError

type Json = dict[str, Any]
type Lines = tuple[tuple[str, str], ...]

MCP_URL = "https://mcp.ramp.com/mcp"
# Ramp's one-time Agent Card tool: the purchase's alone, never in the catalogue.
AGENT_CARD_CREDENTIALS = "ramp_get_agent_card_creds"
# What Ramp adds to every answer for its own agents.
_FOR_RAMPS_AGENTS = ("external_agent_messages", "agent_nps_invitation")
# A reimbursement whose amount, date and merchant Ramp still lets the rep change.
_EDITABLE = ("DRAFT", "REJECTED")

_DATE = {"type": "string", "description": "A day, YYYY-MM-DD."}
_CURSOR = {"type": "string", "description": "The next_page_cursor of the page before."}
_PAGE_SIZE = {"type": "integer", "description": "At most this many, up to 200."}
_TRANSACTION_ID = {"type": "string", "description": "The transaction's transaction_uuid."}
_REIMBURSEMENT_ID = {"type": "string", "description": "The reimbursement's uuid."}
_CARD_ID = {"type": "string", "description": "The card's id, from cards_list."}
_AMOUNT = {
    "type": "object",
    "description": "An amount in the currency's minor units: $42.50 is 4250 USD.",
    "properties": {"amount_minor": {"type": "integer"}, "currency": {"type": "string"}},
    "required": ["amount_minor", "currency"],
}
_NAMES = {"type": "array", "items": {"type": "string"}}


def _object(properties: Json, *required: str) -> Json:
    return {"type": "object", "properties": properties, "required": list(required)}


def _renamed(names: dict[str, str], fixed: Json | None = None) -> Callable[[Json], Json]:
    """Atlas's arguments as Ramp names them, beside the arguments Atlas always sends."""
    return lambda arguments: {
        **(fixed or {}),
        **{names.get(name, name): value for name, value in arguments.items()},
    }


def _given(arguments: Json, names: dict[str, str]) -> Json:
    """The arguments `names` lists that the call gave, each under Ramp's name."""
    return {ramp: arguments[atlas] for atlas, ramp in names.items() if atlas in arguments}


def _amount(arguments: Json) -> Json:
    """An `_AMOUNT` argument as Ramp takes it: a decimal string and its currency code."""
    given = json_object(arguments.get("amount"))
    if not given:
        return {}
    currency = str(given["currency"]).upper()
    return {
        "amount": money.as_major(int(given["amount_minor"]), currency),
        "currency_code": currency,
    }


def _money(answer: Json) -> Json:
    """Ramp's answer for the rep: what it adds for its own agents dropped, amounts as money."""
    return _amounts({key: value for key, value in answer.items() if key not in _FOR_RAMPS_AGENTS})


def _amounts(value: object) -> Any:
    if isinstance(value, list):
        return [_amounts(item) for item in cast(list[object], value)]
    if not isinstance(value, dict):
        return value
    given = cast(Json, value)
    rest = {k: _amounts(v) for k, v in given.items() if k not in ("amount_cents", "amount_decimal")}
    currency, cents, amount = given.get("currency"), given.get("amount_cents"), given.get("amount")
    if not (isinstance(currency, str) and len(currency) == 3):
        return {key: _amounts(item) for key, item in given.items()}
    if isinstance(cents, int) and not isinstance(cents, bool):
        return {**rest, "amount": money.money(cents, currency)}
    if isinstance(amount, int | float | str) and not isinstance(amount, bool):
        try:
            return {**rest, "amount": money.from_major(str(amount), currency)}
        except ArithmeticError:
            pass
    return {key: _amounts(item) for key, item in given.items()}


def _one(rows: str, key: str, wanted: str) -> Callable[[Json, Json], Json]:
    """Reads the one row of the answer's `rows` whose `key` is the argument `wanted`; {} for
    none."""

    def picked(arguments: Json, answer: Json) -> Json:
        listed = answer.get(rows)
        found = cast(list[object], listed) if isinstance(listed, list) else []
        none: Json = {}
        return next((r for r in map(json_object, found) if r.get(key) == arguments[wanted]), none)

    return picked


def _record(named: str, current: Json, day: str) -> tuple[str, Lines, Json | None]:
    """A record as its card shows it: in a few words, its lines, and its amount."""
    amount = json_object(current.get("amount")) or None
    shown = str(amount["display"]) if amount and "display" in amount else ""
    record = ", ".join(part for part in (named, " on ".join(p for p in (shown, day) if p)) if part)
    lines = (("Merchant", named), ("Amount", shown), ("Date", day))
    return record, tuple(line for line in lines if line[1]), amount


def _transaction(current: Json) -> tuple[str, Lines, Json | None]:
    named = str(current.get("merchant_name") or "a transaction")
    return _record(named, current, str(current.get("created_at") or "")[:10])


def _reimbursement(current: Json) -> tuple[str, Lines, Json | None]:
    named = str(current.get("merchant_name") or "a reimbursement")
    record, lines, amount = _record(named, current, str(current.get("transaction_date") or ""))
    more = (("Status", str(current.get("status") or "")), ("Memo", str(current.get("memo") or "")))
    return record, (*lines, *(line for line in more if line[1])), amount


def _yes(value: object) -> str:
    return "Yes" if value else "No"


def _memo_shown(arguments: Json, current: Json) -> Shown:
    record, lines, amount = _transaction(current)
    memo = (
        ("Memo now", current.get("memo") or "None"),
        ("New memo", arguments.get("memo") or "None"),
    )
    return Shown(record, (*lines, *memo), amount)


def _attendees_shown(arguments: Json, current: Json) -> Shown:
    record, lines, amount = _transaction(current)
    you = ["You"] if arguments.get("include_self", True) else []
    people = [*you, *arguments.get("attendee_user_ids", []), *arguments.get("others", [])]
    return Shown(record, (*lines, ("New attendees", ", ".join(people) or "None")), amount)


def _trip_shown(arguments: Json, current: Json) -> Shown:
    record, lines, amount = _transaction(current)
    trip = "Not part of a trip" if arguments.get("not_part_of_trip") else arguments.get("trip_id")
    return Shown(record, (*lines, ("Trip", str(trip or "None"))), amount)


def _transaction_comment_shown(arguments: Json, current: Json) -> Shown:
    record, lines, amount = _transaction(current)
    return Shown(record, (*lines, ("Comment", str(arguments["message"]))), amount)


def _no_receipt_shown(arguments: Json, current: Json) -> Shown:
    missing = current.get("missing_receipt")
    lines = (
        ("Transaction", str(arguments["transaction_id"])),
        ("Missing a receipt", _yes(missing)),
        ("Reason", str(arguments["reason"])),
    )
    warnings = () if missing else ("Ramp says this transaction isn't missing a receipt.",)
    return Shown(f"transaction {arguments['transaction_id']}", lines, None, warnings)


def _reimbursement_comment_shown(arguments: Json, current: Json) -> Shown:
    record, lines, amount = _reimbursement(current)
    return Shown(record, (*lines, ("Comment", str(arguments["message"]))), amount)


def _from_receipt_shown(arguments: Json, current: Json) -> Shown:
    given = json_object(arguments.get("amount"))
    amount = money.money(int(given["amount_minor"]), str(given["currency"])) if given else None
    lines = (
        ("Receipt", str(arguments["receipt_id"])),
        ("Amount", str(amount["display"]) if amount else ""),
        ("Merchant", str(arguments.get("merchant") or "")),
        ("Date", str(arguments.get("date") or "")),
        ("Creates", "A draft reimbursement, not submitted"),
    )
    return Shown(
        f"receipt {arguments['receipt_id']}", tuple(line for line in lines if line[1]), amount
    )


def _reimbursement_edit_shown(arguments: Json, current: Json) -> Shown:
    record, lines, amount = _reimbursement(current)
    given = json_object(arguments.get("amount"))
    new_amount = money.money(int(given["amount_minor"]), str(given["currency"])) if given else None
    changes = (
        ("New amount", str(new_amount["display"]) if new_amount else ""),
        ("New date", str(arguments.get("date") or "")),
        ("New merchant", str(arguments.get("merchant_name") or "")),
        ("New memo", str(arguments.get("memo") or "")),
        ("New trip", str(arguments.get("trip_id") or "")),
    )
    status = str(current.get("status") or "")
    drafted = {"amount", "date", "merchant_name"} & set(arguments)
    warnings = (
        (
            "Ramp changes a reimbursement's amount, date and merchant only while it's a draft or"
            f" rejected; it's {status}.",
        )
        if drafted and status not in _EDITABLE
        else ()
    )
    shown_lines = (*lines, *(line for line in changes if line[1]))
    return Shown(record, shown_lines, new_amount or amount, warnings)


def _submit_shown(arguments: Json, current: Json) -> Shown:
    record, lines, amount = _reimbursement(current)
    status = str(current.get("status") or "")
    warnings = () if status == "DRAFT" else (f"Ramp says it's {status}, not a draft.",)
    return Shown(record, lines, amount, warnings)


def _card_shown(lock: bool) -> Callable[[Json, Json], Shown]:
    def shown(arguments: Json, current: Json) -> Shown:
        named = str(current.get("display_name") or "card")
        record = f"{named} ending {current.get('last_four') or '?'}"
        lines = (("Card", record), ("Locked now", _yes(current.get("is_locked"))))
        warnings: list[str] = []
        if bool(current.get("is_locked")) == lock:
            warnings.append(f"Ramp says it's already {'locked' if lock else 'unlocked'}.")
        if current.get("can_lock_or_unlock") is False:
            warnings.append("Ramp says you can't lock or unlock this card.")
        return Shown(record, lines, None, tuple(warnings))

    return shown


def _trip_create_shown(arguments: Json, current: Json) -> Shown:
    places = [json_object(place) for place in arguments.get("destinations", [])]
    named = [", ".join(str(p[k]) for k in ("city", "state", "country") if p.get(k)) for p in places]
    days = " to ".join(str(arguments[k]) for k in ("start_date", "end_date") if arguments.get(k))
    lines = (
        ("Trip", str(arguments["name"])),
        ("Dates", days),
        ("Destinations", "; ".join(name for name in named if name)),
        ("Purpose", str(arguments.get("purpose") or "")),
    )
    return Shown(str(arguments["name"]), tuple(line for line in lines if line[1]))


def _no_arguments(arguments: Json) -> Json:
    return {}


def _one_reimbursement(arguments: Json) -> Json:
    return {**_REIMBURSEMENT, "reimbursement_uuids": [arguments["reimbursement_id"]]}


def _memo(arguments: Json) -> Json:
    return {
        "transaction_uuid": arguments["transaction_id"],
        "memo": arguments["memo"],
        "user_submitted_fields": ["memo"],
    }


def _card(action: str) -> Callable[[Json], Json]:
    def server_arguments(arguments: Json) -> Json:
        return {"id": arguments["card_id"], "action": action}

    return server_arguments


def _attendees(arguments: Json) -> Json:
    selections = _given(
        arguments,
        {
            "attendee_user_ids": "attendee_uuids",
            "include_self": "include_self_as_attendee",
            "others": "non_ramp_attendees",
        },
    )
    return {
        "transaction_uuid": arguments["transaction_id"],
        "attendee_selections": selections,
        "user_submitted_fields": ["attendee_selections"],
    }


def _trip_selection(arguments: Json) -> Json:
    selection = _given(
        arguments, {"trip_id": "trip_uuid", "not_part_of_trip": "mark_not_part_of_trip"}
    )
    return {
        "transaction_uuid": arguments["transaction_id"],
        "trip_selection": selection,
        "user_submitted_fields": ["trip_selection"],
    }


def _comment(kind: str, wanted: str) -> Callable[[Json], Json]:
    return lambda arguments: {
        "ramp_object_type": kind,
        "ramp_object_uuid": arguments[wanted],
        "message": arguments["message"],
    }


def _from_receipt(arguments: Json) -> Json:
    named = {"receipt_id": "receipt_uuid", "merchant": "merchant", "date": "transaction_date"}
    return {**_given(arguments, named), **_amount(arguments)}


def _reimbursement_edit(arguments: Json) -> Json:
    named = {
        "reimbursement_id": "reimbursement_uuid",
        "date": "reimbursement_date",
        "merchant_name": "merchant_name",
        "memo": "memo",
        "trip_id": "trip_uuid",
    }
    return {**_given(arguments, named), **_amount(arguments)}


def _trip(arguments: Json) -> Json:
    named = {"name": "name", "start_date": "start_date", "end_date": "end_date"}
    trip: Json = {
        **_given(arguments, {**named, "purpose": "trip_purpose"}),
        "are_trip_dates_from_booking_receipt_or_user_input": True,
    }
    if arguments.get("destinations"):
        trip["destinations"] = [{"location": place} for place in arguments["destinations"]]
    return trip


def _with_rationale(action: FinanceAction) -> FinanceAction:
    """`action` sending Ramp the rationale its audit trail asks of every call."""
    shaped = action.server_arguments
    rationale = f"Atlas, the user's assistant, at the user's request: {action.description}"[:1024]

    def server_arguments(arguments: Json) -> Json:
        return {**shaped(arguments), "rationale": rationale}

    return replace(action, server_arguments=server_arguments)


def _read(name: str, call: str, scope: str, description: str, **more: Any) -> FinanceAction:
    return FinanceAction(
        name=name, kind="read", description=description, call=call, scopes=(scope,), **more
    )


def _change(name: str, call: str, scope: str, description: str, **more: Any) -> FinanceAction:
    return FinanceAction(
        name=name, kind="change", description=description, call=call, scopes=(scope,), **more
    )


_TRANSACTION = _renamed({"transaction_id": "id"})
_REIMBURSEMENT = {"reimbursements_to_retrieve": "my_reimbursements"}

_READS = (
    _read("me", "ramp_get_simplified_user_detail", "users:read",
          "Who the user is in Ramp: their name, email and business."),
    _read(
        "transactions_list", "ramp_get_transactions", "transactions:read",
        "The user's Ramp card transactions (or their team's, or those awaiting their approval),"
        " newest first: merchant, amount, state, memo, receipts, trip and the items each is"
        " missing. only_missing_items for those still missing a receipt or memo.",
        arguments=_object({
            "whose": {"type": "string", "enum": ["my_transactions", "transactions_made_by_my_team",
                                                 "transactions_awaiting_my_approval"]},
            "from_date": _DATE, "to_date": _DATE,
            "state": {"type": "string", "enum": ["all", "cleared", "declined", "pending"]},
            "only_missing_items": {"type": "boolean",
                                   "description": "Only those missing a receipt, memo or more."},
            "search": {"type": "string", "description": "Words in the memo, merchant or reason."},
            "page_size": _PAGE_SIZE, "cursor": _CURSOR,
        }),
        server_arguments=_renamed(
            {"whose": "transactions_to_retrieve", "cursor": "next_page_cursor",
             "search": "reason_memo_merchant_or_user_name_text_search"},
            {"transactions_to_retrieve": "my_transactions"},
        ),
    ),
    _read("transaction_get", "ramp_get_full_transaction_metadata", "transactions:read",
          "One transaction: amount, merchant, memo, fund, accounting categories and comments.",
          arguments=_object({"transaction_id": _TRANSACTION_ID}, "transaction_id"),
          server_arguments=_TRANSACTION),
    _read("transaction_missing", "ramp_get_transaction_missing_items", "transactions:read",
          "Whether a transaction is missing its receipt, memo or accounting items.",
          arguments=_object({"transaction_id": _TRANSACTION_ID}, "transaction_id"),
          server_arguments=_TRANSACTION),
    _read("memo_suggestions", "ramp_get_transaction_suggested_memos", "memos:read",
          "Memos Ramp suggests for a transaction.",
          arguments=_object({"transaction_id": _TRANSACTION_ID}, "transaction_id"),
          server_arguments=_TRANSACTION),
    _read(
        "reimbursements_list", "ramp_get_reimbursements", "reimbursements:read",
        "The user's reimbursements: amount, merchant, memo, status, when it's paid and what's"
        " missing.",
        arguments=_object({"search": {"type": "string"}, "from_date": _DATE, "to_date": _DATE,
                           "ids": _NAMES, "page_size": _PAGE_SIZE, "cursor": _CURSOR}),
        server_arguments=_renamed(
            {"search": "search_string", "ids": "reimbursement_uuids", "cursor": "next_page_cursor"},
            _REIMBURSEMENT,
        ),
    ),
    _read("reimbursement_get", "ramp_get_reimbursements", "reimbursements:read",
          "One of the user's reimbursements.",
          arguments=_object({"reimbursement_id": _REIMBURSEMENT_ID}, "reimbursement_id"),
          server_arguments=_one_reimbursement,
          answer=_one("reimbursements", "uuid", "reimbursement_id")),
    _read("reimbursement_receipts", "ramp_get_reimbursement_receipts", "reimbursements:read",
          "The receipts on one of the user's reimbursements.",
          arguments=_object({"reimbursement_id": _REIMBURSEMENT_ID}, "reimbursement_id"),
          server_arguments=_renamed({"reimbursement_id": "reimbursement_uuid"})),
    _read("trips_list", "ramp_get_user_trips", "trips:read", "The user's Ramp trips.",
          arguments=_object({"status": {"type": "string",
                                        "enum": ["completed", "ongoing", "upcoming"]},
                             "page_size": {"type": "integer"}, "cursor": _CURSOR})),
    _read("funds_list", "ramp_get_funds", "limits:read",
          "The user's own funds (their spend limits) and, if asked, what remains on each.",
          arguments=_object({"agent_card_eligible": {"type": "boolean"},
                             "include_balance": {"type": "boolean"},
                             "include_restrictions": {"type": "boolean"}}),
          server_arguments=_renamed({}, {"funds_to_retrieve": "MY_FUNDS"})),
    _read("cards_list", "ramp_list_cards", "cards:read",
          "The user's Ramp cards: name, last four digits, whether locked and spendable."),
    _read("card_get", "ramp_list_cards", "cards:read", "One of the user's Ramp cards.",
          arguments=_object({"card_id": _CARD_ID}, "card_id"),
          server_arguments=_no_arguments, answer=_one("cards", "id", "card_id")),
    _read("agent_card_funds", "ramp_get_agent_card_funds", "cards:read_agentic",
          "The funds a Ramp Agent Card can pay from: balance, per-purchase limit and merchants."),
)  # fmt: skip

_CHANGES = (
    _change(
        "memo_set", "ramp_edit_transaction", "transactions:write",
        "Set the memo on one of the user's transactions; an empty memo clears it.",
        arguments=_object({"transaction_id": _TRANSACTION_ID, "memo": {"type": "string"}},
                          "transaction_id", "memo"),
        server_arguments=_memo,
        guard="transaction_get", card="Set the memo on {record}", shown=_memo_shown,
        holds=("memo",),
    ),
    _change(
        "attendees_set", "ramp_edit_transaction", "transactions:write",
        "Set who attended for one of the user's transactions: Ramp users by id, and others by"
        " name.",
        arguments=_object({"transaction_id": _TRANSACTION_ID, "attendee_user_ids": _NAMES,
                           "include_self": {"type": "boolean"}, "others": _NAMES},
                          "transaction_id"),
        server_arguments=_attendees, guard="transaction_get",
        card="Set the attendees of {record}", shown=_attendees_shown,
    ),
    _change(
        "trip_set", "ramp_edit_transaction", "transactions:write",
        "Put one of the user's transactions on a trip, or mark it not part of one.",
        arguments=_object({"transaction_id": _TRANSACTION_ID, "trip_id": {"type": "string"},
                           "not_part_of_trip": {"type": "boolean"}}, "transaction_id"),
        server_arguments=_trip_selection, guard="transaction_get",
        card="Set the trip of {record}", shown=_trip_shown,
    ),
    _change(
        "no_receipt_reason", "ramp_provide_no_receipt_reason", "receipts:write",
        "Say why one of the user's transactions has no receipt.",
        arguments=_object({"transaction_id": _TRANSACTION_ID, "reason": {"type": "string"}},
                          "transaction_id", "reason"),
        server_arguments=_renamed({"transaction_id": "transaction_uuid"}),
        guard="transaction_missing", card="Say why {record} has no receipt",
        shown=_no_receipt_shown, holds=("missing_receipt",),
    ),
    _change(
        "transaction_comment_add", "ramp_post_comment", "comments:write",
        "Comment on one of the user's transactions.",
        arguments=_object({"transaction_id": _TRANSACTION_ID, "message": {"type": "string"}},
                          "transaction_id", "message"),
        server_arguments=_comment("transaction", "transaction_id"), guard="transaction_get",
        card="Comment on {record}", shown=_transaction_comment_shown,
    ),
    _change(
        "reimbursement_comment_add", "ramp_post_comment", "comments:write",
        "Comment on one of the user's reimbursements.",
        arguments=_object({"reimbursement_id": _REIMBURSEMENT_ID, "message": {"type": "string"}},
                          "reimbursement_id", "message"),
        server_arguments=_comment("reimbursement", "reimbursement_id"),
        guard="reimbursement_get", card="Comment on the reimbursement for {record}",
        shown=_reimbursement_comment_shown,
    ),
    _change(
        "reimbursement_from_receipt", "ramp_create_reimbursement_from_receipt",
        "reimbursements:write",
        "Draft a reimbursement from a receipt already in Ramp (not submitted).",
        arguments=_object({"receipt_id": {"type": "string"}, "amount": _AMOUNT,
                           "merchant": {"type": "string"}, "date": _DATE}, "receipt_id"),
        server_arguments=_from_receipt, card="Draft a reimbursement from {record}",
        shown=_from_receipt_shown,
    ),
    _change(
        "reimbursement_edit", "ramp_edit_reimbursement", "reimbursements:write",
        "Change one of the user's reimbursements: its amount, date and merchant while a draft or"
        " rejected, its memo or trip.",
        arguments=_object({"reimbursement_id": _REIMBURSEMENT_ID, "amount": _AMOUNT,
                           "date": _DATE, "merchant_name": {"type": "string"},
                           "memo": {"type": "string"}, "trip_id": {"type": "string"}},
                          "reimbursement_id"),
        server_arguments=_reimbursement_edit, guard="reimbursement_get",
        card="Change the reimbursement for {record}", shown=_reimbursement_edit_shown,
        holds=("status",),
    ),
    _change(
        "reimbursement_submit", "ramp_submit_reimbursement", "reimbursements:write",
        "Submit one of the user's draft reimbursements for approval.",
        arguments=_object({"reimbursement_id": _REIMBURSEMENT_ID}, "reimbursement_id"),
        server_arguments=_renamed({"reimbursement_id": "reimbursement_uuid"}),
        guard="reimbursement_get", card="Submit the reimbursement for {record}",
        shown=_submit_shown, holds=("status",),
    ),
    _change(
        "card_lock", "ramp_lock_or_unlock_card", "cards:write",
        "Lock one of the user's Ramp cards, so nothing can be charged to it until unlocked.",
        arguments=_object({"card_id": _CARD_ID}, "card_id"),
        server_arguments=_card("lock"),
        guard="card_get", card="Lock {record}", shown=_card_shown(True), holds=("is_locked",),
    ),
    _change(
        "card_unlock", "ramp_lock_or_unlock_card", "cards:write",
        "Unlock one of the user's locked Ramp cards.",
        arguments=_object({"card_id": _CARD_ID}, "card_id"),
        server_arguments=_card("unlock"),
        guard="card_get", card="Unlock {record}", shown=_card_shown(False), holds=("is_locked",),
    ),
    _change(
        "trip_create", "ramp_create_trip", "trips:write",
        "Create a trip in Ramp for the user, from their own dates.",
        arguments=_object({
            "name": {"type": "string"}, "start_date": _DATE, "end_date": _DATE,
            "destinations": {"type": "array", "items": _object(
                {"city": {"type": "string"}, "state": {"type": "string"},
                 "country": {"type": "string"}, "lat": {"type": "number"},
                 "lng": {"type": "number"}}, "lat", "lng")},
            "purpose": {"type": "string"},
        }, "name", "start_date", "end_date"),
        server_arguments=_trip, card="Create the trip {record}", shown=_trip_create_shown,
    ),
)  # fmt: skip

CATALOGUE = Catalogue(provider="ramp", actions=tuple(map(_with_rationale, (*_READS, *_CHANGES))))


async def _who(ramp: FinanceMcp, http: httpx.AsyncClient, access_token: str) -> Account:
    """Who signed in: the Ramp user (the first business's, for one in several), keyed by their id.
    Raises OAuthError."""
    try:
        answer = await ramp.call(http, access_token, "me", {})
    except (ProviderError, httpx.HTTPError) as error:
        raise OAuthError("profile_failed", str(error)) from error
    users = answer.get("users")
    user = json_object(cast(list[object], users)[0]) if isinstance(users, list) and users else {}
    user_id, email = str(user.get("id") or ""), str(user.get("email") or "")
    if not (user_id and email):
        raise OAuthError("no_account", "Ramp didn't say who signed in.")
    named = " ".join(str(user.get(part) or "") for part in ("first_name", "last_name")).strip()
    return Account(email.lower(), named, member=user_id)


RAMP = FinanceMcp(
    server=McpServer(
        provider="ramp",
        name="Ramp",
        resource=MCP_URL,
        issuer="https://mcp.ramp.com",
        scopes=CATALOGUE.scopes,
    ),
    catalogue=CATALOGUE,
    who=_who,
    money=_money,
)


def ramp_app() -> OAuthApp:
    """Ramp's sign-in as the providers list holds it."""
    return RAMP.app()


async def agent_card(http: httpx.AsyncClient, access_token: str, asked: Json) -> OneTimeCard:
    """The rep's Agent Card for one purchase (`asked`: Ramp's `fund_id`, `amount` as a decimal
    string, `currency_code`, `merchant_name`, `merchant_url`, `merchant_country_code`,
    `rationale`), in memory only. Ramp answers at once, asking nobody. Raises ProviderError (Ramp
    refusing, in its words, never holding the card's details), httpx errors when Ramp doesn't
    answer."""
    answer = await mcp.call_tool(
        http, MCP_URL, access_token, AGENT_CARD_CREDENTIALS, asked, server=RAMP.name
    )
    try:
        return _agent_card(answer)
    except (KeyError, TypeError, ValueError, AttributeError):
        # Never the error's own words: they could quote what Ramp sent.
        raise ProviderError("failed", "Ramp's Agent Card couldn't be read.") from None
    finally:
        answer.clear()


def _agent_card(answer: Json) -> OneTimeCard:
    found = answer.get("billing_address")
    given = cast(Json, found) if isinstance(found, dict) else None
    billing = None
    if given is not None:
        billing = BillingAddress(
            line1=str(given.get("line1") or ""),
            line2=str(given.get("line2") or ""),
            city=str(given.get("city") or ""),
            region=str(given.get("state") or ""),
            postal_code=str(given.get("postal_code") or ""),
            country=str(given.get("country") or ""),
        )
    number, cvc = answer["pan"], answer["cvv"]
    if not isinstance(number, str) or not isinstance(cvc, str) or not number or not cvc:
        raise ValueError("no card")
    year = int(answer["expiration_year"])
    return OneTimeCard(
        number=number,
        cvc=cvc,
        expiry_month=int(answer["expiration_month"]),
        expiry_year=year + 2000 if year < 100 else year,
        name=str(answer.get("cardholder_name") or ""),
        billing_address=billing,
    )
