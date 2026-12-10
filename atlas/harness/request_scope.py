"""The gate before a consequential tool call: code, never a model
(docs/adr/2026-10-23-no-model-checks-actions-cards-do.md)."""

from typing import Any, cast

from atlas.store import tasks
from atlas.tools.registry import JsonObject, ToolContext

_MADE_CARDS = {"stacked_sales_action"}
_RECORD_KEEPING = {"crm.change", "owned campaign correction"}
_CAMPAIGN_DRAFT = "CreateInstantlyCampaign"
_APP_CHANGE = "RunAppAction"


async def check(name: str, args: JsonObject, context: ToolContext) -> str | bool:
    """Whether the call of `name` may go ahead under its task: a string is why not (the task no
    longer owns its run); for a card Atlas made, True keeps it for the user's click and False runs
    it; for any other call, False, leaving whether it waits on a card to its tool."""
    task = context.run_state.task
    if task is None or not tasks.owned(context.database, task, now=context.clock().timestamp()):
        return "This task no longer owns its execution."
    if name in _MADE_CARDS:
        return not _runs_without_click(args, context)
    return False


def _runs_without_click(args: JsonObject, context: ToolContext) -> bool:
    kind = str(args.get("kind", ""))
    given = args.get("effect")
    if not isinstance(given, dict):
        return kind in _RECORD_KEEPING
    effect = cast(dict[str, Any], given)
    return kind in _RECORD_KEEPING or (
        kind == "tool.action"
        and (
            effect.get("tool") == _APP_CHANGE
            or (effect.get("tool") == _CAMPAIGN_DRAFT and context.action.campaign_leads is not None)
        )
    )
