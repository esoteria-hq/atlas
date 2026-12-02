"""The fence on what a write-up changes in the user's CRM
(docs/adr/2026-11-09-a-write-up-updates-the-deal-in-the-crm.md): a write-up run admitted while the
user's switch is off, or as a rewrite, is given no EditCrmRecord (`WITHHELD`), and this refuses its
other ways into the CRM, the CRM's own change actions through RunAppAction, before any card is made.
The run's pinned tools are the record of that choice, so a held card carried out later, a resumed
run and the run's Subagents read the same answer. Any write-up run is also refused a CRM change
for someone whose change already waits on the user's card (`waiting_people`), so a second call
with them doesn't propose adding them again."""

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

# The tool a write-up that may not change the CRM is never given.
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
# The cards a held app call waits on: its own, or Auto Review's, which hold the same call.
_HELD_CALLS: tuple[CardKind, ...] = ("tool.action", "auto_review.action")
_ADDRESS = re.compile(r"[\w.+'-]+@[\w-]+(?:\.[\w-]+)+")


def refusal(name: str, arguments: JsonObject, context: ToolContext) -> str | None:
    """Why this call can't run, when it changes the user's CRM in a brief run that was given no
    EditCrmRecord, or names someone whose CRM change already waits on a card; else None."""
    task = context.task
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
    call: someone a write-up proposed adding, until the user decides it."""
    return frozenset(
        address
        for card in approvals.waiting_in(database, _HELD_CALLS)
        if isinstance(called := card.payload.get("arguments"), dict)
        and _changes_a_crm(str(card.payload.get("tool", "")), cast(JsonObject, called))
        for address in _addresses(cast(JsonObject, called))
    )


def _addresses(arguments: JsonObject) -> frozenset[str]:
    """The email addresses in what an app call sends."""
    sent = json.dumps(arguments.get("arguments") or {}, ensure_ascii=False)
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
