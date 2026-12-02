"""A finance provider's catalogue: Atlas's own actions over its tools or endpoints, which is the
allow-list (docs/adr/2026-10-12-every-finance-change-waits-for-a-finance-card.md). Each action has
Atlas's name, whether it reads or changes, its arguments' JSON schema, what it does, the server's
tool or endpoint it calls and how its answer is read, the read that guards a change, what of that
read must still hold when the rep approves, and how a Finance card describes it (`Shown`). A
catalogue with no changes (Mercury's, Expensify's) says what the rep is told when asked for one.
Finding actions by the rep's words, an action as the model reads it, checking a call's arguments
against its schema before any request, and telling an ask to move money from any other.

Catalogues are written by hand from each provider's published tool list
(`.scratch/finance-connections/catalogue.md`); a server's own tool list, descriptions and
annotations are never read. Nothing that moves money between bank accounts is ever in one.
"""

import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from typing import Any, Literal, cast

from jsonschema import Draft202012Validator

type Json = dict[str, Any]
type ActionKind = Literal["read", "change"]

# The JSON schema of an action taking no arguments.
NO_ARGUMENTS: Json = {"type": "object", "properties": {}}


def _as_given(arguments: Json) -> Json:
    return arguments


def _as_answered(arguments: Json, answer: Json) -> Json:
    return answer


@dataclass(frozen=True)
class Shown:
    """What a Finance card shows of a change: the record it touches in a few words (`record`, for
    the card's one line), labelled lines (the record as its guard read it, then the change), the
    money involved (`money.money`'s shape), and what the rep should know before approving."""

    record: str = ""
    lines: tuple[tuple[str, str], ...] = ()
    money: Json | None = None
    warnings: tuple[str, ...] = ()


def _arguments_shown(arguments: Json, current: Json) -> Shown:
    return Shown(lines=tuple((name, str(value)) for name, value in arguments.items()))


@dataclass(frozen=True)
class FinanceAction:
    """One thing Atlas may do in a finance provider."""

    # Atlas's name for it, as the model calls it: "expenses_list".
    name: str
    kind: ActionKind
    # What it does, for the model.
    description: str
    # The server's tool (an MCP provider) or "METHOD /path" (an API provider) it calls.
    call: str
    # Its arguments' JSON schema, an object's, in Atlas's own names.
    arguments: Json = field(default_factory=lambda: NO_ARGUMENTS)
    # Atlas's arguments as the server names them; as given unless the server's differ.
    server_arguments: Callable[[Json], Json] = _as_given
    # The server's answer as Atlas reads it, given Atlas's arguments; as answered unless the
    # action reads one record out of a list (Ramp's card by its id).
    answer: Callable[[Json, Json], Json] = _as_answered
    # For a change: the read that shows what it would change, run again before it executes.
    guard: str | None = None
    # For a change: the guard's arguments, from the change's; by default those of the change's
    # arguments the guard takes.
    guard_arguments: Callable[[Json], Json] | None = None
    # For a change: the card's one line, `str.format` over its arguments and `record`.
    card: str = ""
    # For a change: what its card shows, from its arguments and what its guard read now.
    shown: Callable[[Json, Json], Shown] = _arguments_shown
    # For a change: the guard read's fields the card shows as they stand, which must be the same
    # when the rep approves, or the change isn't made.
    holds: tuple[str, ...] = ()
    # For a change: what the rep is told once it is made, from its arguments and the app's answer
    # (a payment link's address); None: "<the app> made the change."
    made: Callable[[Json, Json], str] | None = None
    # The scopes the provider's sign-in must grant for it.
    scopes: tuple[str, ...] = ()


@dataclass(frozen=True)
class Catalogue:
    """Every action Atlas may take in one provider, in the order the model is shown them."""

    provider: str
    actions: tuple[FinanceAction, ...]
    # What the rep is told when asked to change anything here and the catalogue has no changes;
    # empty means "Atlas never changes anything in <the provider>: do it in <the provider>."
    no_changes: str = ""

    @property
    def changes(self) -> bool:
        """Whether any of its actions is a change."""
        return any(action.kind == "change" for action in self.actions)

    def action(self, name: str) -> FinanceAction | None:
        return next((action for action in self.actions if action.name == name), None)

    @property
    def scopes(self) -> tuple[str, ...]:
        """Every scope the actions need, each once, in the order they first need it."""
        return tuple(dict.fromkeys(scope for action in self.actions for scope in action.scopes))


class BadArguments(ValueError):
    """The arguments don't fit the action's schema; says how, for the model."""


def described(provider: str, action: FinanceAction) -> Json:
    """An action as the model reads it in `ListFinanceActions`."""
    return {
        "app": provider,
        "action": action.name,
        "does": action.kind,
        "description": action.description,
        "arguments": action.arguments,
    }


def search(actions: Iterable[FinanceAction], query: str) -> list[FinanceAction]:
    """The actions the rep's words name (any word in an action's name or description), best
    first; every action, in order, when the words are empty."""
    wanted = _words(query)
    if not wanted:
        return list(actions)
    scored: list[tuple[int, int, FinanceAction]] = []
    for order, action in enumerate(actions):
        named, about = _words(action.name), _words(action.description)
        score = sum(3 if word in named else 1 if word in about else 0 for word in wanted)
        if score:
            scored.append((-score, order, action))
    return [action for _, _, action in sorted(scored, key=lambda entry: entry[:2])]


# The words of an action's name that ask to move money between accounts.
_MOVING_MONEY = frozenset(
    {"transfer", "payout", "wire", "ach", "money", "withdraw", "withdrawal", "pay", "payment",
     "billpay", "remittance"}
)  # fmt: skip


def moves_money(name: str) -> bool:
    """Whether an action name asks to move money (`send_money`, `transfer`, `payout_create`):
    Atlas never does, so no catalogue holds one and the ask is refused in those words."""
    return bool(_words(name) & _MOVING_MONEY)


# What each change's yes does on its Finance card, by Atlas's name for it; every change of every
# catalogue has one (tests/api/test_yes_words.py).
YES: dict[str, str] = {
    "attendees_set": "Save attendees",
    "card_lock": "Lock card",
    "card_unlock": "Unlock card",
    "customer_create": "Create customer",
    "customer_update": "Update customer",
    "estimate_create": "Create draft",
    "estimate_update_draft": "Update draft",
    "contact_create": "Create contact",
    "invoice_create": "Create invoice",
    "invoice_update_draft": "Update draft",
    "invoice_email": "Send invoice",
    "invoice_finalize": "Finalize invoice",
    "invoice_send": "Send invoice",
    "invoice_void": "Void invoice",
    "memo_set": "Save memo",
    "no_receipt_reason": "Save reason",
    "payment_link_create": "Create payment link",
    "receipt_from_url": "Attach receipt",
    "refund": "Refund",
    "reimbursement_comment_add": "Comment",
    "reimbursement_edit": "Update reimbursement",
    "reimbursement_from_receipt": "Draft reimbursement",
    "reimbursement_submit": "Submit reimbursement",
    "subscription_cancel": "Cancel subscription",
    "subscription_price_change": "Change price",
    "transaction_comment_add": "Comment",
    "trip_create": "Create trip",
    "trip_set": "Save trip",
}


def checked(action: FinanceAction, arguments: object) -> Json:
    """`arguments` when they fit the action's schema: an object with every required argument,
    none it doesn't name, each of its type and among its choices. Raises BadArguments."""
    if not isinstance(arguments, dict):
        raise BadArguments(f"{action.name}'s arguments are an object.")
    given = cast(Json, arguments)
    _fits(action.name, action.arguments, given)
    if action.arguments.get("additionalProperties") is False:
        validator = cast(Any, Draft202012Validator)(action.arguments)
        error = next(validator.iter_errors(given), None)
        if error:
            raise BadArguments(f"{action.name}: {error.message}")
    return given


def _fits(path: str, schema: Json, value: object) -> None:
    kind = schema.get("type")
    kinds = cast(list[str], kind) if isinstance(kind, list) else [kind] if kind else []
    if kinds and not any(_is(value, each) for each in kinds):
        raise BadArguments(f"{path} must be {' or '.join(kinds)}.")
    choices = schema.get("enum")
    if isinstance(choices, list) and value not in choices:
        listed = ", ".join(str(choice) for choice in cast(list[object], choices))
        raise BadArguments(f"{path} must be one of {listed}.")
    if isinstance(value, dict):
        _fits_object(path, schema, cast(Json, value))
    items = schema.get("items")
    if isinstance(value, list) and isinstance(items, dict):
        for index, item in enumerate(cast(list[object], value)):
            _fits(f"{path}[{index}]", cast(Json, items), item)


def _fits_object(path: str, schema: Json, value: Json) -> None:
    properties = cast(Json, schema.get("properties") or {})
    if not properties and "properties" not in schema:
        return
    unknown = sorted(set(value) - set(properties))
    if unknown:
        raise BadArguments(f"{path} takes no {', '.join(unknown)}.")
    required = cast(list[str], schema.get("required") or [])
    missing = [name for name in required if value.get(name) is None]
    if missing:
        raise BadArguments(f"{path} needs {', '.join(missing)}.")
    for name, given in value.items():
        if given is not None or "null" in str(properties[name].get("type")):
            _fits(f"{path}.{name}" if path else name, cast(Json, properties[name]), given)


def _is(value: object, kind: str) -> bool:
    match kind:
        case "string":
            return isinstance(value, str)
        case "integer":
            return isinstance(value, int) and not isinstance(value, bool)
        case "number":
            return isinstance(value, int | float) and not isinstance(value, bool)
        case "boolean":
            return isinstance(value, bool)
        case "array":
            return isinstance(value, list)
        case "object":
            return isinstance(value, dict)
        case "null":
            return value is None
        case _:
            return True


def _words(text: str) -> set[str]:
    return {word.rstrip("s") for word in re.findall(r"[a-z0-9]+", text.lower()) if len(word) > 1}
