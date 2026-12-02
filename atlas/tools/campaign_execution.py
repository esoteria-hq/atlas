"""Campaign actions preserve guarded provider receipts and show confirmed outcomes.

An operation in the rep's Atlas-supplied workspace answers in Atlas's words, never its supplier's
name (`atlas.supplier_words`)."""

import json
from collections.abc import Callable
from contextlib import suppress
from dataclasses import replace
from typing import Any, cast

from atlas.authority import AuthorityChanged
from atlas.campaign_types import Campaign
from atlas.store import campaign_operations, prospect_imports, tasks
from atlas.store.connections import find_connection
from atlas.supplier_words import unnamed
from atlas.tools.campaign_skills import unchanged
from atlas.tools.registry import FinishedCall, JsonObject, ToolContext, dispatch
from atlas.tools.saved import answered


async def run(
    campaign: Campaign,
    tool: str,
    arguments: JsonObject,
    needs: tuple[str, ...],
    connection_id: str,
    context: ToolContext,
    *,
    identity: str = "",
    check: Callable[[], None] | None = None,
    reserved: Callable[[str], None] | None = None,
    historical: bool = False,
) -> dict[str, Any]:
    """Once reserved, a receipt survives failure or ownership loss; replay never repeats it."""
    task = context.task
    if task is None:
        raise ValueError("An active task owns campaign work.")
    if not historical:
        unchanged(campaign, context)
    receipt = campaign_operations.begin(
        context.database,
        campaign,
        task,
        context.instruction_revision,
        tool,
        arguments,
        needs,
        now=context.clock().timestamp(),
        identity=identity or connection_id + json.dumps(arguments, sort_keys=True),
        historical=historical,
    )
    if receipt["reused"]:
        return displayed(
            {**receipt, "message": "Reused campaign receipt; no external work repeated."}, context
        )
    if reserved:
        reserved(receipt["operation_id"])
    prior_guard = context.authority_guard

    def guard() -> None:
        if prior_guard:
            prior_guard()
        try:
            if not historical:
                unchanged(campaign, context)
            campaign_operations.current(
                context.database,
                campaign,
                task,
                context.instruction_revision,
                context.clock().timestamp(),
                historical=historical,
            )
            connection = find_connection(context.database, connection_id)
            if connection is None or connection.state != "connected":
                raise ValueError("The selected campaign connection changed or was removed.")
            if check:
                check()
        except ValueError as error:
            raise AuthorityChanged(str(error)) from error

    nested = replace(
        context,
        tool_call_id=receipt["call_id"],
        authority_guard=guard,
        provider_connection_ids=frozenset({connection_id}),
    )
    outcome = await dispatch(tool, json.dumps(arguments), nested, offered=context.offered)
    output = outcome.output
    selected = find_connection(context.database, connection_id)
    if selected is not None and selected.atlas_supplied:
        # Atlas's own workspace: the rep and the model never hear its supplier's name.
        output = unnamed(output)
    tasks.complete_step(context.database, task, receipt["call_id"], output)
    result: dict[str, Any] = json.loads(output)
    if outcome.ok:
        with suppress(ValueError):
            _, _, result = prospect_imports.recorded_call(
                context.database, task.id, receipt["call_id"]
            )
    status = campaign_operations.finish(
        context.database, receipt["operation_id"], result, now=context.clock().timestamp()
    )
    if status == "uncertain":
        campaign_operations.mark_uncertain(context.database, task.id, receipt["call_id"])
    return displayed(
        {
            **receipt,
            "status": status,
            "result": result,
            "message": _outcome_message(status, result),
        },
        context,
    )


def _outcome_message(status: str, result: JsonObject) -> str:
    if status == "completed" and isinstance(result.get("message"), str):
        return result["message"]
    return {
        "completed": "Campaign step completed.",
        "waiting": "This campaign step is ready for your approval.",
        "failed": "This campaign step couldn't be completed.",
        "uncertain": "Atlas couldn't confirm whether this campaign step completed.",
    }.get(status, "This campaign step is in progress.")


def leaves_work_waiting(call: FinishedCall) -> bool:
    """A campaign operation whose receipt is uncertain, started or waiting ends the run, worked or
    not: the next run reconciles it rather than acting again."""
    return call.result.get("status") in {"uncertain", "started", "waiting"}


def displayed(receipt: JsonObject, context: ToolContext) -> JsonObject:
    result = receipt.get("result")
    if isinstance(result, dict):
        for flag in ("error", "uncertain"):
            if flag in result:
                receipt[flag] = result[flag]
    if receipt.get("status") in {"uncertain", "started"}:
        receipt["uncertain"] = True
    if not isinstance(result, dict) or len(json.dumps(result, ensure_ascii=False)) <= 30000:
        return receipt
    result = dict(cast(JsonObject, result))
    selected = {
        key: result[key]
        for key in ("source", "receipt_id", "status", "result_id", "error", "uncertain")
        if key in result
    }
    return {
        **receipt,
        "result": {**selected, **answered(context, "Campaign operation result", result, 30000)},
    }
