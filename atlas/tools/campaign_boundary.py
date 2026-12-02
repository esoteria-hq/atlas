"""Campaign-owned effects must pass the durable plan dispatcher, including tool-call aliases."""

import json

from atlas.sales_apps import discoverable_app
from atlas.store import tasks
from atlas.tool_names import DRAFT_EXTERNAL_MESSAGE, PLATFORM, current_tool_call
from atlas.tools.app_rules import how_it_runs
from atlas.tools.registry import JsonObject, ToolContext

_EFFECTS = {
    "SendEmail",
    "EditCrmRecord",
    "FindApolloEmails",
    "RunClayResearch",
    "CreateInstantlyCampaign",
    "LaunchInstantlyCampaign",
}


def refusal(name: str, arguments: JsonObject, context: ToolContext) -> str | None:
    task = context.task
    if task is None:
        return None
    effect = name in _EFFECTS
    if name == DRAFT_EXTERNAL_MESSAGE:
        effect = arguments.get(PLATFORM) == "email"
    elif name == "RunAppAction":
        provider = str(arguments.get("app", ""))
        app = discoverable_app(provider)
        effect = bool(app and how_it_runs(app, str(arguments.get("action", ""))) != "reads")
    elif name == "RunInstantlyMethod":
        effect = arguments.get("method") in {"activateCampaign", "bulkAddLeads", "patchCampaign"}
    if not effect:
        return None
    root = tasks.root(context.database, task)
    owned = context.database.execute(
        "SELECT 1 FROM campaign_tasks WHERE task_id IN (?,?) LIMIT 1", (task.id, root.id)
    ).fetchone()
    if not owned:
        return None
    # One kept before its tool was renamed names it as it was (`atlas.tool_names`).
    started = context.database.execute(
        "SELECT tool, arguments_json FROM campaign_operations WHERE task_id=? AND call_id=? "
        "AND status='started'",
        (task.id, context.tool_call_id),
    ).fetchall()
    if any(current_tool_call(tool, json.loads(given))[0] == name for tool, given in started):
        return None
    return (
        "Use the retained campaign's RunCampaignStep, SendCampaignMessage, LaunchCampaign or "
        "CreateCampaignCrmNote dispatcher for this effect. Direct calls cannot bypass its"
        " revision, "
        "recipient, Stop or duplicate-send fences. A separately requested "
        "response has its own task."
    )
