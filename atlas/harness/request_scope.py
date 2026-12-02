"""The gate before a consequential tool call: code, never a model
(docs/adr/2026-10-23-no-model-checks-actions-cards-do.md). A call runs while its task still owns its
run. What reaches people, spends or is protected waits on its own card by the rules the tools and
the action decision's edit policy (`action_decision.edits`) hold; a card Atlas made for sales work
(`stacked_sales_action`) runs without the user's click only for a CRM edit, a change in one of the
user's apps that the app says needs no card, a correction to a campaign Atlas runs, the paused draft
such a campaign makes as it launches, or an effect the server's records show the accepted quote
covers."""

from typing import Any, cast

from atlas.store import stackless_campaigns, tasks
from atlas.tools.registry import JsonObject, ToolContext

# Checks of a card Atlas already made, asking whether it may run without the user's click.
_MADE_CARDS = {"stacked_sales_action"}
# A campaign's own record keeping: reversible, and never anyone's inbox or money.
_RECORD_KEEPING = {"crm.change", "owned campaign correction"}
# The paused draft a campaign Atlas runs makes as it launches (`LaunchCampaign`, which hands it
# the campaign's people): it sends nothing until the launch, which the user already decided.
_CAMPAIGN_DRAFT = "CreateInstantlyCampaign"
# A change in one of the user's apps that the app itself says needs no card
# (`AppActions.waits_on_card`; one that does is never checked here, `stacked_sales.execute`).
_APP_CHANGE = "RunAppAction"


async def check(name: str, args: JsonObject, context: ToolContext) -> str | bool:
    """Whether the call of `name` may go ahead under its task: a string is why not (the task no
    longer owns its run); for a card Atlas made, True keeps it for the user's click and False runs
    it; for any other call, False, leaving whether it waits on a card to its tool."""
    task = context.task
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
    if kind in _RECORD_KEEPING or (
        kind == "tool.action"
        and (
            effect.get("tool") == _APP_CHANGE
            or (effect.get("tool") == _CAMPAIGN_DRAFT and context.campaign_leads is not None)
        )
    ):
        return True
    connection = args.get("connection_id")
    covering = stackless_campaigns.authorizing(
        context.database,
        context.tool_call_id,
        kind,
        effect,
        connection if isinstance(connection, str) else None,
    )
    return covering is not None
