"""Owning routine execution progress; staged updates never claim completion before the task ends.
A run also reads what its routine delivered over the past 7 days (`routine_deliveries`)."""

import json
from datetime import UTC, datetime

from atlas.config import rep_timezone
from atlas.store import execution_cards, routine_deliveries, routine_memory, routine_recovery, tasks
from atlas.store.db import transaction
from atlas.store.lifecycles import TASKS
from atlas.tools.registry import JsonObject, ToolContext, register, tool_error


def progress(args: JsonObject, context: ToolContext) -> str:
    task = context.task
    if (
        task is None
        or task.parent_id
        or not tasks.owned(context.database, task, now=context.clock().timestamp())
    ):
        return tool_error("Only the active owning routine execution can access its progress.")
    card = execution_cards.find(context.database, task.id)
    if card is None or card.routine_id is None:
        return tool_error("This task is not a routine occurrence.")
    if args.get("action") == "delivered":
        return read_delivered(args, context, card.routine_id)
    current_scope = context.database.execute(
        "SELECT scope FROM routine_memory WHERE routine_id=?", (card.routine_id,)
    ).fetchone()
    if not current_scope or current_scope[0] != card.memory_scope:
        return tool_error(
            "Routine sources or work changed; this execution cannot update the new memory scope."
        )
    if args.get("action") == "read":
        return read_progress(args, context, card)
    if args.get("action") != "update":
        return tool_error("Choose read, update or delivered.")
    update = {
        k: v
        for k, v in args.items()
        if k in {"processed_items", "pending_items", "notes", "resolved_tasks"}
    }
    for key in ("processed_items", "pending_items", "resolved_tasks"):
        if key in update and (
            not isinstance(update[key], list)
            or len(update[key]) > 200
            or any(not isinstance(v, str) or not v.strip() or len(v) > 300 for v in update[key])
        ):
            return tool_error(
                "Progress items must be up to 200 nonempty strings of at most 300 characters."
            )
    if "notes" in update and (not isinstance(update["notes"], str) or len(update["notes"]) > 4000):
        return tool_error("Progress notes must be text of at most 4000 characters.")
    for resolved_id in update.get("resolved_tasks", []):
        resolved_card = execution_cards.find(context.database, resolved_id)
        resolved_task = tasks.find(context.database, resolved_id)
        if (
            resolved_card is None
            or resolved_card.routine_id != card.routine_id
            or resolved_card.memory_scope != card.memory_scope
            or resolved_task is None
            or resolved_task.status not in TASKS.group("not_done")
        ):
            return tool_error(
                "Resolve only this routine's failed/stopped executions in the current scope."
            )
    quiet = args.get("quiet")
    if quiet is not None:
        if not isinstance(quiet, bool):
            return tool_error("quiet must be a boolean.")
        # A run that found nothing to report finishes quietly: it stays in What Atlas did, never
        # a card saying there's nothing (live 2026-10-20 "Gmail inbox: no replies needed" was
        # one). Whether a run has something to say is its own call, from its instruction.
        if (
            quiet
            and context.database.execute(
                "SELECT 1 FROM published_files WHERE task_id=?", (task.id,)
            ).fetchone()
        ):
            return tool_error("This execution published a deliverable and must report it.")
    with transaction(context.database):
        routine_memory.stage(context.database, task.id, update)
        if quiet is not None:
            context.database.execute(
                "UPDATE routine_progress SET quiet=? WHERE task_id=?", (quiet, task.id)
            )
    return json.dumps(
        {"message": "Progress retained; completed items commit when this execution finishes."}
    )


# How far back a run reads what its routine delivered, and how many deliveries a page holds.
DELIVERED_DAYS = 7
_DELIVERED_PAGE = 20


def read_delivered(args: JsonObject, context: ToolContext, routine_id: str) -> str:
    """The full text of what the routine delivered over the past `DELIVERED_DAYS` days, newest
    first, a page at a time: each result shown to the user and the lines told in its chat."""
    offset = args.get("offset", 0)
    if not isinstance(offset, int) or isinstance(offset, bool) or offset < 0:
        return tool_error("Use a nonnegative delivery offset.")
    now = context.clock().timestamp()
    task = context.task
    deliveries, more = routine_deliveries.delivered(
        context.database,
        routine_id,
        since=now - DELIVERED_DAYS * 86400,
        leave_out=task.id if task else "",
        offset=offset,
        limit=_DELIVERED_PAGE,
    )
    zone = rep_timezone() or UTC

    def at(moment: float) -> str:
        return datetime.fromtimestamp(moment, zone).isoformat(timespec="minutes")

    shown: list[JsonObject] = []
    for delivery in deliveries:
        entry: JsonObject = {
            "task_id": delivery.task_id,
            "delivered_at": at(delivery.delivered_at),
            "title": delivery.title,
            "text": delivery.text,
            "your_move": delivery.your_move,
        }
        shown.append(entry)
    return json.dumps(
        {
            "deliveries": shown,
            "since": at(now - DELIVERED_DAYS * 86400),
            "next_offset": offset + _DELIVERED_PAGE if more else None,
        },
        ensure_ascii=False,
    )


def read_progress(args: JsonObject, context: ToolContext, card: execution_cards.Card) -> str:
    """Page full progress for the owning routine and one optional unfinished attempt."""
    if card.routine_id is None:
        return tool_error("This task is not a routine occurrence.")
    memory = routine_memory.read(context.database, card.routine_id)
    offset = args.get("offset", 0)
    if not isinstance(offset, int) or isinstance(offset, bool) or offset < 0:
        return tool_error("Use a nonnegative processed-item offset.")
    selected = args.get("unfinished_task")
    if selected is not None:
        if not isinstance(selected, str):
            return tool_error("Choose an unfinished task id.")
        selected_card = execution_cards.find(context.database, selected)
        row = context.database.execute(
            "SELECT t.status,t.result,p.progress_json,c.scheduled_at FROM tasks t "
            "JOIN execution_cards c ON c.task_id=t.id "
            "LEFT JOIN routine_progress p ON p.task_id=t.id WHERE t.id=?",
            (selected,),
        ).fetchone()
        if (
            selected_card is None
            or row is None
            or selected_card.routine_id != card.routine_id
            or selected_card.memory_scope != card.memory_scope
            or row[0] == "completed"
        ):
            return tool_error("Choose an unfinished task in this routine's current scope.")
        memory["unfinished"] = [
            {
                "task_id": selected,
                "status": row[0],
                "at": row[3],
                "result": row[1][:2000],
                "progress": json.loads(row[2] or "{}"),
            }
        ]
    else:
        for attempt in memory["unfinished"]:
            attempt["progress"] = routine_memory.preview_progress(attempt["progress"], 8)
    ledgers = [memory["progress"]] + ([memory["unfinished"][0]["progress"]] if selected else [])
    more = False
    for ledger in ledgers:
        for key in ("processed_items", "resolved_tasks"):
            items = ledger.get(key, [])
            more = more or len(items) > offset + 200
            ledger[key] = items[offset : offset + 200]
    memory["next_offset"] = offset + 200 if more else None
    task = context.task
    memory["retries"] = {
        "used": routine_recovery.retries_used(context.database, task.id) if task else 0,
        "most": routine_recovery.MOST_RETRIES,
    }
    return json.dumps(memory)


register(
    "UpdateRoutineProgress",
    {
        "description": (
            "This routine's own memory across runs and what it delivered. Works only on the "
            "routine this run belongs to: not for changing the routine itself (UpdateRoutine). "
            "Returns, for read, what earlier runs recorded and the retries used; for delivered, "
            "a page of deliveries and next_offset; for update, that it is kept.\n"
            "- read: what earlier runs recorded (processed items, unfinished items, notes), to "
            "compare against.\n"
            "- update, before you finish: processed_items (ids you verified you've handled), "
            "pending_items (still unfinished), notes with evidence, and resolved_tasks (earlier "
            "failed or stopped runs you verified are now resolved). Updates are saved only if the "
            "run finishes successfully. Record an external action as done only when you've "
            "confirmed it happened.\n"
            "- delivered: the full text of what this routine delivered over the past 7 days, "
            "newest first, each with when it was delivered: the results shown to the user and "
            "the lines told in the chat the routine came from. Quiet runs delivered nothing. "
            "Pages of 20; pass next_offset as offset for more.\n"
            "- quiet: a run with nothing to report (nothing found, nothing changed, no file "
            "made) sets quiet=true and finishes without a card; set quiet=false for a verified "
            "finding worth showing. The routine's instruction says what is worth showing and "
            "what happens when nothing is new: a reminder it asks for is always shown.\n"
            "- failures: record every unsuccessful attempt in notes, with what failed and when. A "
            "passing failure that a later look can fix stays quiet: finish quiet; for a "
            "one-off check move its next run later with routine update (at), and for a "
            "schedule whose result can't wait bring its next run earlier (next_run). Show it "
            "when it means a promised result won't arrive or won't arrive in time, when trying "
            "again can't help any more, or when the user has to do something (a sign-in, a "
            "permission, a decision)."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": ["read", "update", "delivered"],
                    "description": "Required. read, update or delivered.",
                },
                "offset": {
                    "type": "integer",
                    "description": "read: the processed-item offset; delivered: the delivery "
                    "offset (next_offset).",
                },
                "unfinished_task": {
                    "type": "string",
                    "description": "Read one retained unfinished task with paginated progress.",
                },
                "quiet": {
                    "type": "boolean",
                    "description": "Updates start quiet; set quiet=false for a verified "
                    "finding worth showing.",
                },
                "processed_items": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": ("For update: the ids of items you verified you've handled."),
                },
                "pending_items": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "For update: the ids of items still unfinished.",
                },
                "notes": {
                    "type": "string",
                    "description": "For update: notes for later runs, with evidence.",
                },
                "resolved_tasks": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Prior failed/stopped tasks verified resolved.",
                },
            },
            "required": ["action"],
        },
    },
    progress,
    namespace="atlas",
    step=("check", "this routine's progress"),
)
