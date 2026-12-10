"""`StartWakeUp`: the hourly round's and tidy-up's way to start a Wake-up.

See docs/adr/2026-11-15-one-run-per-open-item.md."""

import json
import sqlite3
from typing import cast

from atlas import config
from atlas.harness.agent import Agent
from atlas.proactive import event_dispatch
from atlas.store import (
    card_redos,
    execution_cards,
    heartbeat_file,
    open_item_runs,
    open_items,
    round_wake_ups,
    tasks,
)
from atlas.store.db import transaction
from atlas.tools import round_wake_up
from atlas.tools.registry import JsonObject, ToolContext, tool_error


class _QueueFull(Exception): ...


def start(agent: Agent, args: JsonObject, context: ToolContext) -> str:
    """Start the Wake-up `args` asks for (`open_item`, `why`, `sources`, `area`) and answer started
    (saying it waits when other work runs on its Open item or record, which it starts after) or
    refused."""
    database = context.database
    by = round_wake_ups.starter(database, context.run_state.task)
    if by is None:
        return tool_error("Only the hourly round or the hourly tidy-up starts a Wake-up this way.")
    if not config.proactivity_settings().enabled:
        return tool_error("No Wake-up started: proactivity is off, so Atlas starts no work.")
    now = context.clock().timestamp()
    identifier = str(args.get("open_item", ""))
    item = open_items.get(database, identifier)
    redoing = (
        execution_cards.item_card(database, item.id, besides="", now=now)
        if item is not None and by.origin == "tidy_up"
        else None
    )
    refused = _refused(database, by.task_id, identifier, item, redoing)
    if refused or item is None:
        return tool_error(refused or "")
    area = args.get("area")
    if area is None:
        return tool_error(
            "Name the area whose Tune check found this, or none for any other finding."
        )
    if area == round_wake_up.NO_AREA:
        area = None
    elif not (isinstance(area, str) and area in heartbeat_file.NAMES):
        return tool_error(
            f"{area!r} is not a work area: name one of {', '.join(heartbeat_file.NAMES)}, or none."
        )
    if area is not None and area not in {check.area for check in heartbeat_file.kept()}:
        return tool_error(
            f"{heartbeat_file.NAMES[area]} has no Tune check: name an area only "
            "for what its Tune check found."
        )
    found = round_wake_ups.observation(
        item,
        str(args.get("why", "")).strip(),
        _sources(args.get("sources")),
        by,
        now,
        card=redoing,
        area=area,
    )
    try:
        with transaction(database):
            task_id = event_dispatch.enqueue(agent, database, found, now)
            if task_id is None:
                raise _QueueFull
    except _QueueFull:
        return tool_error("No Wake-up started: the task queue is full. A later round can start it.")
    started = tasks.find(database, task_id)
    held = (
        open_item_runs.held_by(database, started, now=now, owner=agent.owner) if started else None
    )
    return json.dumps(
        {
            "started": True,
            "open_item": item.id,
            "task_id": task_id,
            **(
                {
                    "waits": f"Task {held} is working on the same Open item or record; this "
                    "Wake-up starts once it ends, and sees what it did."
                }
                if held
                else {}
            ),
        }
    )


def _refused(
    connection: sqlite3.Connection,
    round_task: str,
    identifier: str,
    item: open_items.Item | None,
    redoing: str | None,
) -> str | None:
    if item is None:
        return (
            f"There is no Open item {identifier!r}: name one by its id, as reading the Open items "
            "(UpdateOpenItems read) lists it."
        )
    if item.status != "open":
        return f"Open item {item.id} is closed, so there is nothing to work on."
    if item.monitoring != "active":
        return (
            f"Open item {item.id} is {item.monitoring}: only the user resumes it, so leave it be."
        )
    if round_wake_ups.started_this_round(connection, round_task, item.id):
        return f"This run already started a Wake-up for it (Open item {item.id})."
    if redoing is not None and card_redos.draft_waits(connection, redoing):
        return (
            f"Card {redoing} holds a draft waiting for the user's yes, and a draft is never "
            "redone just to offer new times or look new. If it no longer applies (the time it "
            "offers went by, the meeting happened, what it answers was settled), withdraw the "
            "card with UpdateOpenItems withdraw_card saying why. If its source changed what the "
            "draft says (a new price in the CRM, the meeting moved), withdraw the card saying "
            "what changed, then start a Wake-up for its item again: its new card brings a "
            "corrected draft. Otherwise leave it: it ends by itself at its end time."
        )
    work = round_wake_ups.work_on(connection, item.id, redoing=redoing)
    if work is not None:
        return (
            f"Open item {item.id} is already being worked on (task {work}): leave it to the work "
            "doing it."
        )
    return None


def _sources(named: object) -> list[round_wake_ups.Source]:
    found: list[round_wake_ups.Source] = []
    for each in cast(list[object], named) if isinstance(named, list) else []:
        source = cast(dict[str, object], each) if isinstance(each, dict) else {}
        record = source.get("record")
        if isinstance(record, str) and record.strip():
            found.append(
                round_wake_ups.Source(
                    record.strip(),
                    str(source.get("connection_id") or ""),
                    str(source.get("product") or ""),
                )
            )
    return found
