"""What an app action may do, by its app's sheet in the apps table and the words of its name
(`.scratch/more-apps/spec.md`, "What runs, what waits, what never happens"). Never an MCP server's
annotations, nor its description: old Atlas found paid reveals annotated read-only.

Sales apps use the shared sales policy, which permits owner directories and relationship
removal while refusing administration, purchases, credentials, schema writes and deletion.
Other apps retain their existing sheets and conservative name rules.

What an action that spends credits may cost is its sheet's figure (a costlier one when the call
sets an argument the sheet names: true, or a list or object with something in it) times the items
the call runs on, or, where each item costs what it asks for (FullEnrich's contacts, by their
`enrich_fields`), what each asks for summed; one the sheet doesn't list, or lists with its cost
only in words, has no estimate. A search's results are held to its sheet's caps before it runs or
is estimated. What an action that launches starts, and how many people it adds, are the arguments
its sheet names.

An argument the app's entry says Atlas never sends (Gamma's `sharingOptions`) is never offered,
and a call giving one is refused.

An app whose actions that spend credits take an argument saying the rep agreed to spend
(SignalHire's `spend_credits_confirmed`) never has it from a call Atlas makes, nor offers it: only
the call a cost card's Approve runs carries it (`atlas.approvals.app_spends`).
"""

import math
import re
from collections.abc import Collection, Mapping
from dataclasses import dataclass
from typing import Literal, cast

from atlas.apps import ApiRoute, App, AskedFor, CreditAction, LaunchAction
from atlas.sales_policy import SALES_SHELVES, app_runs

# What an action does: never run; only reads, costing nothing (the sheet's free reads); spends
# the rep's credits; starts a campaign or sequence or adds people to one that is sending; or
# changes something else (the sheet's free changes, or on a CRM any action it doesn't list).
type Runs = Literal["never", "reads", "spends_credits", "launches", "changes"]

# The shelves whose every action but its free reads spends credits.
_SPENDING_SHELVES = frozenset({"find_people", "research"})

# The words of a name that say it does what Atlas never does in any app.
_NEVER_WORDS = frozenset(
    {
        # Deleting, archiving or emptying anything.
        *("delete", "deletes", "destroy", "purge", "erase", "trash", "archive", "empty"),
        # Cancelling, buying and topping up.
        *("cancel", "cancels", "buy", "purchase", "purchases", "order", "orders", "checkout"),
        "topup",
        # Keys and secrets.
        *("key", "keys", "apikey", "apikeys", "secret", "secrets", "token", "tokens"),
        *("password", "passwords", "credential", "credentials"),
        # Who is in the account and what they may do.
        *("user", "users", "member", "members", "invite", "invites", "invitation"),
        *("invitations", "role", "roles", "permission", "permissions"),
        # Paying.
        *("billing", "invoice", "invoices", "subscription", "subscriptions"),
        *("payment", "payments"),
    }
)


def how_it_runs(app: App, action: str) -> Runs:
    """What `action` of `app` does, as its sheet says, else as its name and the app's shelf
    say: on Find people and Research, anything the sheet doesn't list spends credits; for an app
    whose sheet lists all it offers (GitHub's), anything it doesn't list is never run."""
    if app.shelf in SALES_SHELVES:
        return app_runs(app, action)
    if action in app.never:
        return "never"
    if isinstance(app.route, ApiRoute) and action in app.route.research_bounds:
        return "reads"
    if action in app.free:
        return "reads"
    if action in app.changes:
        return "changes"
    if any(launch.action == action for launch in app.launches):
        return "launches"
    if any(spends.action == action for spends in app.credits):
        return "spends_credits"
    if app.only_listed:
        return "never"
    if says_never(action) or not set(app.never_words).isdisjoint(_words(action)):
        return "never"
    return "spends_credits" if app.shelf in _SPENDING_SHELVES else "changes"


@dataclass(frozen=True)
class Cost:
    """What a call of an action that spends credits may cost, as its cost card estimates it."""

    # The estimate; None when the app's sheet has no figure for the action.
    credits: float | None
    # The app charges only when it finds something, so it may spend less, down to nothing.
    up_to: bool


def cost(app: App, action: str, arguments: Mapping[str, object]) -> Cost:
    """What calling `action` of `app` with `arguments` may cost: the sheet's credits for each
    charge (the most of those the arguments it sets make costlier), a charge for each
    `items_per_charge` of the items the call runs on (a part counting whole), the items one unless
    the sheet names the argument holding them; or, where the sheet prices each item by what it
    asks for, those prices summed over the items."""
    listed = next((spends for spends in app.credits if spends.action == action), None)
    if listed is None or listed.credits_per_item is None:
        return Cost(None, listed is not None and listed.only_on_result)
    if listed.asked_for is not None:
        return Cost(_asked_for(listed, listed.credits_per_item, arguments), listed.only_on_result)
    costlier = [more for path, more in listed.costlier_when.items() if _set(_at(arguments, path))]
    each = max([listed.credits_per_item, *costlier])
    items = _items(_at(arguments, listed.items)) if listed.items else 1
    charges = math.ceil(items / listed.items_per_charge)
    return Cost(charges * each, listed.only_on_result)


def _asked_for(listed: CreditAction, each: float, arguments: Mapping[str, object]) -> float:
    """What the items of a call cost by what each asks for (`CreditAction.asked_for`), summed: an
    item asking for none the sheet prices costs `each`, and a call naming no list of items is one
    such item."""
    asked = cast(AskedFor, listed.asked_for)
    given = _at(arguments, listed.items) if listed.items else None
    items = cast(list[object], given) if isinstance(given, list) else [None]
    total = 0.0
    for item in items:
        named = _at(cast(Mapping[str, object], item), asked.argument)
        wanted = cast(list[object], named) if isinstance(named, list) else []
        priced = [credits for name, credits in asked.credits.items() if name in wanted]
        total += sum(priced) if priced else each
    return total


def capped(
    app: App, action: str, arguments: Mapping[str, object], accepts: Collection[str]
) -> dict[str, object]:
    """`arguments` with each argument the sheet caps for `action` held to its cap: a larger or
    unreadable number lowered to it, and one the call leaves out set to it where the action
    `accepts` that argument (its input schema's properties), or the object argument a capped dot
    path is in (Icypeas's `pagination.size`), the rest of that object kept."""
    held = dict(arguments)
    for cap in app.caps:
        top = cap.argument.split(".")[0]
        if cap.action != action or (top not in held and top not in accepts):
            continue
        asked = _whole(_at(held, cap.argument))
        held = _with(held, cap.argument, min(asked, cap.at_most) if asked else cap.at_most)
    return held


def unconfirmed(app: App, arguments: Mapping[str, object]) -> dict[str, object]:
    """`arguments` without the one saying the rep agreed to spend (`App.confirms_spending`)."""
    return {name: value for name, value in arguments.items() if name != app.confirms_spending}


def never_sent(app: App, arguments: Mapping[str, object]) -> str | None:
    """The first of `arguments` Atlas never sends to `app` (`App.never_arguments`); None when
    there is none."""
    return next((name for name in arguments if name in app.never_arguments), None)


def offered_schema(app: App, schema: Mapping[str, object]) -> dict[str, object]:
    """An action's input `schema` as Atlas offers it: without the argument saying the rep agreed
    to spend, nor those Atlas never sends, among its properties or those it requires."""
    withheld = {app.confirms_spending, *app.never_arguments} - {None}
    properties, required = schema.get("properties"), schema.get("required")
    if not isinstance(properties, dict) or withheld.isdisjoint(cast(dict[str, object], properties)):
        return dict(schema)
    every = unconfirmed(app, cast(dict[str, object], properties))
    offered: dict[str, object] = {
        **schema,
        "properties": {name: value for name, value in every.items() if name not in withheld},
    }
    if isinstance(required, list):
        offered["required"] = [r for r in cast(list[object], required) if r not in withheld]
    return offered


def _at(arguments: Mapping[str, object], path: str) -> object:
    """The argument at `path`, a name or a dot path into an object argument; None when there is
    none."""
    value: object = arguments
    for name in path.split("."):
        value = cast(Mapping[str, object], value).get(name) if isinstance(value, dict) else None
    return value


def _with(arguments: Mapping[str, object], path: str, value: object) -> dict[str, object]:
    """`arguments` with `value` at `path`, a name or a dot path into an object argument, making
    the object where there is none (or something else is there)."""
    name, _, rest = path.partition(".")
    if not rest:
        return {**arguments, name: value}
    inner = arguments.get(name)
    within: Mapping[str, object] = cast(dict[str, object], inner) if isinstance(inner, dict) else {}
    return {**arguments, name: _with(within, rest, value)}


@dataclass(frozen=True)
class Launched:
    """What a call of an action that launches starts, as its launch card shows it."""

    # What the app calls what it launches, such as sequence.
    called: str
    # The campaign or sequence the call names (its id there); None when it names none.
    campaign: str | None
    # How many people it adds; None when it adds nobody (a start sends to everyone in it).
    people: int | None


def launched(launch: LaunchAction, arguments: Mapping[str, object]) -> Launched:
    """What calling `launch` with `arguments` starts: the campaign its argument names, and the
    people its arguments hold, counted together (a list by its length, words by the addresses or
    ids in them, separated by commas)."""
    named = arguments.get(launch.campaign)
    campaign = None if named is None or named == "" else str(named)
    if not launch.people:
        return Launched(launch.called, campaign, None)
    return Launched(launch.called, campaign, sum(_people(arguments.get(a)) for a in launch.people))


def _people(given: object) -> int:
    if isinstance(given, list):
        return len(given)  # pyright: ignore[reportUnknownArgumentType] - only the count is read, never the items
    if isinstance(given, str):
        return len([part for part in given.split(",") if part.strip()])
    return 0 if given is None else 1


def _items(given: object) -> int:
    """How many items an argument holds: a list's length, or a whole number's value (written as
    words too); one when the call leaves it out or gives something else."""
    if isinstance(given, list):
        return len(given)  # pyright: ignore[reportUnknownArgumentType] - only the count is read, never the items
    whole = _whole(given)
    return 1 if whole is None else whole


def _whole(given: object) -> int | None:
    """The whole number an argument holds, written as words too; None when it holds none."""
    if isinstance(given, str) and given.strip().isdigit():
        return int(given)
    if isinstance(given, int) and not isinstance(given, bool) and given >= 0:
        return given
    return None


def _set(given: object) -> bool:
    """Whether an argument is set: true, words saying so, or a list or object with something in
    it (a filter given values)."""
    if isinstance(given, str):
        return given.strip().casefold() in {"true", "yes", "1"}
    if isinstance(given, list | dict):
        return bool(given)  # pyright: ignore[reportUnknownArgumentType] - only whether it is empty is read, never the items
    return given is True


def says_never(action: str) -> bool:
    """Whether the name `action` says it does what Atlas never does in any app."""
    words = _words(action)
    topped_up = any(a == "top" and b == "up" for a, b in zip(words, words[1:], strict=False))
    return topped_up or not _NEVER_WORDS.isdisjoint(words)


def _words(name: str) -> list[str]:
    spaced = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", name)
    return re.findall(r"[a-z0-9]+", spaced.lower())
