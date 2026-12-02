"""Run selected campaign preparation through the existing guarded dispatcher once."""

import json
from typing import cast

from atlas.approvals.sales_exclusions import campaign_problem
from atlas.apps import app_named
from atlas.campaign_types import Campaign, Route, requirements
from atlas.store import campaign_progress, campaign_work, campaigns
from atlas.store.prospects import find_list
from atlas.tool_names import current_name
from atlas.tools.action_words import USES_CREDITS
from atlas.tools.app_rules import how_it_runs
from atlas.tools.campaign_execution import leaves_work_waiting, run
from atlas.tools.registry import Effects, JsonObject, ToolContext, register, tool_error


async def step(args: JsonObject, context: ToolContext) -> str:
    try:
        campaign = campaigns.find(context.database, str(args.get("campaign_id", "")))
        if campaign is None or context.task is None:
            raise ValueError("Select an existing campaign in an active task.")
        if (
            type(args.get("expected_revision")) is not int
            or args["expected_revision"] != campaign.revision
        ):
            raise ValueError("Campaign revision changed; read the current plan.")
        needs = requirements(args.get("requirements", []))
        tool = current_name(str(args.get("tool", "")))
        arguments = args.get("arguments", {})
        if (
            not isinstance(arguments, dict)
            or not needs
            or set(needs) - set(campaign.plan.requirements)
        ):
            raise ValueError("Select outstanding plan requirements and object arguments.")
        arguments, route = _selected(campaign, tool, needs, cast(JsonObject, arguments), context)
        return json.dumps(
            await run(
                campaign,
                tool,
                arguments,
                needs,
                route.connection_id,
                context,
                check=lambda: (
                    _paid(campaign, route, arguments, context) if tool == "RunAppAction" else None
                ),
            )
        )
    except (ValueError, TypeError) as error:
        return tool_error(str(error))


def _selected(
    campaign: Campaign, tool: str, needs: tuple[str, ...], raw: object, context: ToolContext
) -> tuple[JsonObject, Route]:
    arguments = dict(cast(JsonObject, raw))
    route = next(
        (
            route
            for route in campaign.plan.routes
            if route.tool == tool
            and set(needs) <= set(route.requirements)
            and (not route.action or route.action == arguments.get("action"))
        ),
        None,
    )
    if route is None or tool not in context.offered:
        raise ValueError("Choose an available operation from the current campaign routes.")
    if tool == "RunAppAction":
        if arguments.get("app") != route.provider:
            raise ValueError("The app must match the plan's selected connected provider.")
        app = app_named(route.provider)
        if app is None or how_it_runs(app, str(arguments.get("action", ""))) not in {
            "reads",
            "spends_credits",
        }:
            raise ValueError(
                "Use RunCampaignStep for preparation reads and credit use; outbound actions "
                "need exact campaign recipients and drafts."
            )
        if arguments.get("connection") not in {None, route.connection_id}:
            raise ValueError("Use the plan's exact selected connection.")
        arguments["connection"] = route.connection_id
        if how_it_runs(app, str(arguments.get("action", ""))) == "spends_credits":
            _paid(campaign, route, arguments, context)
    elif tool not in {"FindApolloProspects", "FindApolloEmails", "RunClayResearch"}:
        raise ValueError(
            "This campaign preparation operation is unsupported; inspect capabilities."
        )
    if tool in {"FindApolloEmails", "RunClayResearch"}:
        listed = find_list(context.database, str(arguments.get("list", "")))
        if listed is None or listed.id != campaign.plan.prospect_list_id:
            raise ValueError("Use this campaign's retained Prospect list.")
        candidates = campaign_progress.people(context.database, campaign.plan, campaign.id)
        eligible = [
            row.row
            for row in candidates
            if not (
                (
                    assessment := campaign_work.prepared(
                        context.database, campaign.id, campaign.plan, row, "qualification"
                    )
                )
                and assessment["value"].get("qualifies") is False
            )
        ]
        requested = arguments.get("rows", eligible)
        if (
            not isinstance(requested, list)
            or not requested
            or any(
                type(row) is not int or row not in eligible for row in cast(list[object], requested)
            )
        ):
            raise ValueError("Choose current unexcluded campaign rows within the requested count.")
        arguments["rows"] = requested
    return arguments, route


def _paid(campaign: Campaign, route: Route, arguments: JsonObject, context: ToolContext) -> None:
    app = app_named(route.provider)
    if app is None or how_it_runs(app, str(arguments.get("action", ""))) != "spends_credits":
        return
    parameters = arguments.get("arguments", {})
    if not isinstance(parameters, dict):
        raise ValueError("Use the actual provider argument object.")
    selected = campaign_progress.people(context.database, campaign.plan, campaign.id)
    if problem := campaign_problem(
        cast(JsonObject, parameters),
        app_id=route.provider,
        action=str(arguments.get("action", "")),
        allowed=[row.prospect for row in selected],
        limit=campaign.plan.desired_count,
    ):
        raise ValueError(problem)


register(
    "RunCampaignStep",
    {
        "description": "Run one selected campaign preparation route through existing tools "
        "and scope checks. "
        + USES_CREDITS
        + " Completed exact work is reused across tasks. Unknown effects and pending receipts "
        "block replay. "
        "A composite operation can produce several requirements; actual returned evidence "
        "alone establishes completion. "
        "Use the returned call_id with SaveAppProspects in the source task; "
        "a reused receipt still names its original evidence task. Not for writing a person's "
        "assessment or draft (UpdateCampaignPerson). Returns the step's operation id, call_id, "
        "status and the tool's result.",
        "parameters": {
            "type": "object",
            "properties": {
                "campaign_id": {
                    "type": "string",
                    "description": "Required. The campaign's id.",
                },
                "expected_revision": {
                    "type": "integer",
                    "minimum": 1,
                    "description": "Required. The campaign's revision as ReadCampaign gave it.",
                },
                "requirements": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": (
                        "Required. The plan's outstanding requirements this step produces, such"
                        " as email."
                    ),
                },
                "tool": {
                    "type": "string",
                    "description": "Required. The tool of the plan's route for those requirements.",
                },
                "arguments": {
                    "type": "object",
                    "description": "Required. That tool's arguments.",
                },
            },
            "required": ["campaign_id", "expected_revision", "requirements", "tool", "arguments"],
            "additionalProperties": False,
        },
    },
    step,
    spends_credits=True,
    ends_run=leaves_work_waiting,
    namespace="atlas",
    step=("run", "campaign preparation"),
    effects=Effects(scope_checked=True, acts=True, made_or_sent=True),
)
