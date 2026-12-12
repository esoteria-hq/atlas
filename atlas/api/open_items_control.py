"""Atomically maintain an Open item's outcome document, Next check and routines."""

import json
import sqlite3
from dataclasses import dataclass
from typing import cast

from atlas.api import ambient_decision, item_cards, one_watch, open_item_scope
from atlas.api import routines as rpc_routines
from atlas.api.item_cards import CardAccounts
from atlas.api.routine_chat import ToolConnection
from atlas.harness.agent import Agent
from atlas.store import (
    execution_cards,
    next_check_authority,
    open_item_checks,
    open_item_routines,
    open_item_runs,
    open_item_search,
    open_items,
    open_items_file,
    task_directions,
    tasks,
)
from atlas.store.db import transaction
from atlas.tools.open_items import as_store_operation, maintain
from atlas.tools.registry import JsonObject, ToolContext, tool_error
from atlas.tools.second_items import active_embedder
from atlas.tools.untrusted import carries_a_secret


async def invoke(
    agent: Agent, accounts: CardAccounts, args: JsonObject, context: ToolContext
) -> str:
    """Apply one Open items operation with its check kept in step; resolving an item also stops
    the routines Atlas made for it (`open_item_routines`), named in the result, and takes its cards,
    shown or still to come (on a close as done, only those still waiting on the user), letting go
    of the work they held (`open_item_cards.leave_with`); withdrawing
    one of its live cards is `item_cards.withdraw`."""
    if args.get("action") == "withdraw_card":
        return await item_cards.withdraw(agent, accounts, args, context)
    stopped: list[open_item_routines.Stopped] = []
    left: list[str] = []
    try:
        operation = as_store_operation(args, context)
        if isinstance(operation, str):
            return operation
        if refused := _on_mail_left_asleep(operation, context):
            return refused
        if refused := one_watch.refused_item(operation, context):
            return tool_error(refused)
        result = _invoke(operation, context, stopped, left)
    except ValueError as error:
        return tool_error(str(error))
    _sync_cloud_embedding(operation, result, context)
    await item_cards.let_go(agent, accounts, context.database, left)
    connection = ToolConnection(context.database, agent, accounts)
    for routine in stopped:
        await rpc_routines.after_stop(connection, routine.routine_id, routine.task_ids)
    return result


def _on_mail_left_asleep(operation: JsonObject, context: ToolContext) -> str | None:
    if operation.get("action") != "add" or rep_directed(context):
        return None
    refs = cast(list[dict[str, str]], operation.get("source_refs") or [])
    unwritten = ambient_decision.left_asleep_unwritten(context.database, refs)
    if not unwritten:
        return None
    return tool_error(
        "Nothing was written: no person wrote "
        + "; ".join(f'"{subject}"' for subject in unwritten)
        + " to the user, they didn't ask Atlas to watch it, and the Decision model left it "
        "asleep, so work Atlas started itself opens no item on it. If it changes an open item, "
        "add it to that item's Sources; otherwise leave it. The user can ask about it in chat."
    )


def _invoke(
    args: JsonObject,
    context: ToolContext,
    stopped: list[open_item_routines.Stopped],
    left: list[str],
) -> str:
    with transaction(context.database):
        open_item_checks.align_controls(context.database, context.clock().timestamp())
        if (
            args.get("action") in {"edit", "advance", "reopen"}
            and args.get("monitoring") == "active"
        ):
            old = open_items.get(context.database, str(args.get("id", "")))
            if old and old.monitoring != "active" and not rep_directed(context):
                return tool_error("A source event cannot resume paused or stopped monitoring.")
        result = maintain(args, context, rep_directed=rep_directed(context), stopped=left)
        parsed = json.loads(result)
        if args.get("action") not in {"read", "search", "get"} and isinstance(
            parsed.get("item"), dict
        ):
            item = open_items.get(context.database, parsed["item"]["id"])
            assert item is not None and context.run_state.task is not None
            _keep_authority(
                item, _Setter(context.database, context.run_state.task, context.clock().timestamp())
            )
            if item.status == "open" and not rep_directed(context):
                execution_cards.claim(context.database, context.run_state.task.id, item.id)
                open_item_runs.touch(
                    context.database,
                    context.run_state.task,
                    [item.id],
                    now=context.clock().timestamp(),
                )
        if args.get("action") == "resolve":
            result = _stop_routines(result, context, stopped)
        return result


def _sync_cloud_embedding(operation: JsonObject, result: str, context: ToolContext) -> None:
    if operation.get("action") in {"read", "search", "get"}:
        return
    embedder, model_name = active_embedder()
    if embedder is None:
        return
    parsed = json.loads(result)
    if not isinstance(parsed.get("item"), dict):
        return
    item = open_items.get(context.database, str(parsed["item"]["id"]))
    if item is not None:
        open_item_search.sync_embedding(
            context.database,
            item,
            now=context.clock().timestamp(),
            embedder=embedder,
            model_name=model_name,
        )


def _stop_routines(
    result: str, context: ToolContext, stopped: list[open_item_routines.Stopped]
) -> str:
    parsed = json.loads(result)
    if not isinstance(parsed.get("item"), dict) or context.run_state.task is None:
        return result
    item = open_items.get(context.database, parsed["item"]["id"])
    assert item is not None
    into = open_items_file.merged_into(item.status, item.inactive_reason)
    target = open_items.get(context.database, into) if into else None
    if target is not None and target.status == "open":
        parsed["stopped_routines"] = []
        return json.dumps(parsed, ensure_ascii=False)
    stopped.extend(
        open_item_routines.stop_for(
            context.database, item, context.run_state.task, context.clock().timestamp()
        )
    )
    parsed["stopped_routines"] = [
        {"id": routine.routine_id, "name": routine.name} for routine in stopped
    ]
    return json.dumps(parsed, ensure_ascii=False)


def rep_directed(context: ToolContext) -> bool:
    """Whether the user is directing this work: their chat or Compose, or their own discussion of a
    card. Atlas-started work, including a workflow admitted for an event, is not."""
    if context.run_state.trigger in {"chat", "compose"}:
        return True
    if context.run_state.task is None:
        return False
    root = tasks.root(context.database, context.run_state.task)
    return execution_cards.rep_discussion(context.database, root.id, root.session_id)


@dataclass(frozen=True)
class _Setter:
    database: sqlite3.Connection
    task: tasks.Task
    now: float


def _keep_authority(item: open_items.Item, setter: _Setter) -> None:
    database, task = setter.database, setter.task
    root = tasks.root(database, task)
    kept = next_check_authority.of(database, item.id)
    ends_at = open_item_scope.ends_at(
        item, database, task, setter.now, kept.ends_at if kept else None
    )
    card = execution_cards.find(database, root.id)
    own_check = bool(card and card.origin_kind == "check" and card.open_item_id == item.id)
    said: list[str] = [] if own_check else task_directions.rep_instructions(database, root)
    helper: list[str] = [task.instruction] if task.parent_id else []
    limits = list(dict.fromkeys([*said, *helper]))
    scope = json.dumps({"authority_limits": [*(kept.limits if kept else []), *limits]})
    if len(scope) > 24000 or carries_a_secret(scope):
        raise ValueError("Simplify the retained outcome scope and keep credentials out of it.")
    next_check_authority.keep(database, item.id, root, limits=limits, ends_at=ends_at)
