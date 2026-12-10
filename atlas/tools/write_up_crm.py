"""The fence on what a write-up changes in the user's CRM
(docs/adr/2026-11-09-a-write-up-updates-the-deal-in-the-crm.md)."""

import json
import re
import sqlite3
from typing import cast

from atlas.card_kinds import CardKind
from atlas.rolodex_sources import is_crm
from atlas.sales_apps import discoverable_app
from atlas.store import approvals, brief_notes, tasks
from atlas.store.frozen_prompts import frozen_tool_catalog, frozen_tools
from atlas.tools.app_rules import how_it_runs
from atlas.tools.registry import JsonObject, ToolContext, capability_names

WITHHELD = frozenset({"EditCrmRecord"})
SWITCHED_OFF = (
    "This write-up changes nothing in the user's CRM: they switched CRM updates after calls off."
    " Say under **CRM** that updates after calls are switched off, and change nothing."
)
REWRITE = (
    "This write-up changes nothing in the user's CRM: the deal was already updated from this"
    " meeting's first write-up. Say under **CRM** what you would have changed, and change nothing."
)
WAITING = (
    "A CRM change for {people} is already waiting on the user's card: don't propose it again."
    " Say under **CRM** that it waits on their card, not that it is done."
)
_HELD_CALLS: tuple[CardKind, ...] = ("tool.action", "auto_review.action", "crm.change")
_ADDRESS = re.compile(r"[\w.+'-]+@[\w-]+(?:\.[\w-]+)+")


def refusal(name: str, arguments: JsonObject, context: ToolContext) -> str | None:
    """Why this call can't run, when it changes the user's CRM in a brief run that was given no
    EditCrmRecord, or names someone whose CRM change already waits on a card; else None."""
    task = context.run_state.task
    if task is None or not _changes_a_crm(name, arguments):
        return None
    root = tasks.root(context.database, task)
    if root.toolset != "brief":
        return None
    pinned = capability_names(
        frozen_tools(context.database, root.session_id),
        frozen_tool_catalog(context.database, root.session_id),
    )
    if WITHHELD.isdisjoint(pinned):
        return REWRITE if brief_notes.updates_crm(context.database) else SWITCHED_OFF
    waiting = _addresses(arguments) & waiting_people(context.database)
    return WAITING.format(people=", ".join(sorted(waiting))) if waiting else None


def waiting_people(database: sqlite3.Connection) -> frozenset[str]:
    """Every address, lowercase, that a CRM change still waiting on the user's card names in its
    call: someone a write-up proposed adding or editing, until the user decides it."""
    found: set[str] = set()
    for card in approvals.waiting_in(database, _HELD_CALLS):
        if card.kind == "crm.change":
            found.update(_addresses(card.payload))
        elif isinstance(called := card.payload.get("arguments"), dict) and _changes_a_crm(
            str(card.payload.get("tool", "")), cast(JsonObject, called)
        ):
            found.update(_addresses(cast(JsonObject, called)))
    return frozenset(found)


def _addresses(arguments: JsonObject) -> frozenset[str]:
    sent = json.dumps(arguments, ensure_ascii=False)
    return frozenset(found.lower() for found in _ADDRESS.findall(sent))


def _changes_a_crm(name: str, arguments: JsonObject) -> bool:
    if name in WITHHELD:
        return True
    if name != "RunAppAction":
        return False
    app = discoverable_app(str(arguments.get("app", "")))
    return bool(
        app and is_crm(app.id) and how_it_runs(app, str(arguments.get("action", ""))) != "reads"
    )
