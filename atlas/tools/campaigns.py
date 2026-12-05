"""Retain campaign intentions with actual selected connections and effective skill versions; a
campaign Atlas runs on a paid Sales quote (the first planned on it, which alone it funds) checks
addresses only when the rep asks, and one its quote's Atlas mailboxes send is planned to send from
them."""

import json
from dataclasses import asdict, replace

from atlas.campaign_types import Plan, Route, parse_plan
from atlas.connections import crm_changes
from atlas.store import campaigns, stackless_campaigns, work_area_rules
from atlas.store.connections import find_connection
from atlas.store.prospects import list_by_id
from atlas.store.stackless_campaigns import Funding
from atlas.tools.action_words import USES_CREDITS
from atlas.tools.campaign_manage import manage
from atlas.tools.campaign_plan_schema import plan_schema
from atlas.tools.campaign_provider_control import pause
from atlas.tools.campaign_skills import versions
from atlas.tools.connected import reachable_from
from atlas.tools.registry import Effects, JsonObject, ToolContext, register, tool_error


async def campaign_plan(args: JsonObject, context: ToolContext) -> str:
    """Create a private plan; the plan never authorizes a provider call or a future send."""
    try:
        action = args.get("action")
        if set(args) - {"action", "plan", "campaign_id", "expected_revision", "changes"}:
            raise ValueError("Use only the declared campaign plan fields.")
        if context.task is None:
            raise ValueError("An active task owns the campaign plan.")
        funded = None
        if action == "create":
            funded = stackless_campaigns.unspent(context.database, context.task)
            plan = _atlas_run(parse_plan(args.get("plan")), args.get("plan"), funded)
        elif action == "revise":
            previous = campaigns.find(context.database, str(args.get("campaign_id", "")))
            if previous is None:
                raise ValueError("That campaign does not exist.")
            changes = args.get("changes")
            if not isinstance(changes, dict) or not changes:
                raise ValueError("Supply the changed plan fields.")
            fields = json.loads(json.dumps(asdict(previous.plan)))
            fields.update(changes)
            if "mode" in changes and "requirements" not in changes:
                fields["requirements"] = []
            plan = parse_plan(fields)
        else:
            raise ValueError("Choose create or revise.")
        plan = _selected(plan, context)
        effective = versions(plan, context)
        if action == "create":
            saved = campaigns.create(
                context.database,
                context.task,
                plan,
                effective,
                context.instruction_revision,
                now=context.clock().timestamp(),
            )
            work_area_rules.campaign_made(context.database, saved.session_id)
            if funded is not None:
                stackless_campaigns.fund(context.database, saved.id, funded.quote_id)
        else:
            revision = args.get("expected_revision")
            if type(revision) is not int:
                raise ValueError("Read the current campaign and supply its expected_revision.")
            saved = campaigns.revise(
                context.database,
                context.task,
                str(args.get("campaign_id", "")),
                revision,
                plan,
                effective,
                context.instruction_revision,
                now=context.clock().timestamp(),
            )
        result = (
            await pause(saved.id, context)
            if action == "revise" and saved.status == "paused"
            else None
        )
        return json.dumps(
            {
                "campaign": asdict(saved),
                "provider_control": result,
                "message": f"Saved campaign plan: {plan.name}.",
            }
        )
    except (ValueError, TypeError) as error:
        return tool_error(str(error))


def _atlas_run(plan: Plan, given: object, funded: Funding | None) -> Plan:
    """A campaign Atlas runs (its task's paid Sales quote, `funded`, sends it and funds no other
    campaign yet) checks addresses only when the rep asks: its plan's own requirements, else the
    defaults less verification
    (docs/adr/2026-10-15-atlas-run-campaigns-follow-the-reps-words-not-fixed-sending-rules.md).
    One its quote's Atlas mailboxes send, planned naming no sender, sends from every one of them
    still the rep's (bought on it, or the rep's own it names) in the Atlas-supplied workspace they
    were bought in; refused while there are none."""
    if funded is None:
        return plan
    if not isinstance(given, dict) or "requirements" not in given:
        plan = replace(
            plan, requirements=tuple(r for r in plan.requirements if r != "verification")
        )
    if funded.mailbox or plan.sender_connection_id or plan.sender_accounts:
        return plan
    if not funded.atlas_mailboxes:
        raise ValueError(
            "The Atlas mailboxes this quote sends from aren't bought yet, or have ended, so the"
            " campaign can't be planned to send from them: the Quote card says how their order"
            " went."
        )
    return replace(
        plan,
        sender_connection_id=funded.connection_id,
        sender_accounts=funded.atlas_mailboxes,
    )


def _selected(plan: Plan, context: ToolContext) -> Plan:
    routes: list[Route] = []
    for route in plan.routes:
        connection = find_connection(context.database, route.connection_id)
        if connection is None or connection.state != "connected":
            raise ValueError("Select an available connected account for every campaign route.")
        if route.tool not in context.offered:
            raise ValueError("The selected operation is unavailable to this task.")
        if route.provider and route.provider != connection.provider:
            raise ValueError("The route provider does not match its actual connected account.")
        routes.append(replace(route, provider=connection.provider))
    if plan.sender_connection_id:
        connection = find_connection(context.database, plan.sender_connection_id)
        if connection is None or connection.state != "connected":
            raise ValueError("Choose an available connected sending account.")
    sender = find_connection(context.database, plan.sender_connection_id)
    external_recording = sender and sender.settings.get("crm_recording") == "yes"
    if (
        plan.crm_sync
        and (plan.mode == "send" or plan.crm_connection_id)
        and (plan.crm_connection_id or not external_recording)
    ):
        available = [
            reach for reach in reachable_from(context, None) if crm_changes.changeable(reach)
        ]
        selected = (
            [reach for reach in available if reach.connection.id == plan.crm_connection_id]
            if plan.crm_connection_id
            else available
        )
        if len(selected) > 1 or plan.crm_connection_id and len(selected) != 1:
            raise ValueError(
                "Choose one available connected CRM account for campaign synchronization."
            )
        if selected:
            plan = replace(plan, crm_connection_id=selected[0].connection.id)
    if plan.prospect_list_id and list_by_id(context.database, plan.prospect_list_id) is None:
        raise ValueError("Choose an existing retained Prospect list.")
    return replace(plan, routes=tuple(routes))


async def update_campaign(args: JsonObject, context: ToolContext) -> str:
    """UpdateCampaign: create or revise a campaign's plan, or pause, resume or stop its work."""
    if args.get("action") in {"pause", "resume", "stop"}:
        return await manage(args, context)
    return await campaign_plan(args, context)


register(
    "UpdateCampaign",
    {
        "description": "Change one Atlas-owned campaign, the one write tool for what Atlas keeps"
        " of it. create or revise saves this requested campaign's durable plan, audience, count,"
        " exclusions, voice, sequence, connected routes and effective skill versions. This"
        " private plan grants no execution authority. Draft/research plans never authorize"
        " sending. "
        + USES_CREDITS
        + " Choose actual connected account IDs and offered operations; inspect live schemas"
        " before dispatch. A selected route is an intention, not proof of capability or"
        " readiness.\n"
        "pause/resume or stop remaining Atlas-owned campaign work. Use the current revision;"
        " lifecycle changes advance its fence so queued/busy calls cannot use the old plan."
        " Stop requires a new campaign to restart. This never recalls an accepted email or"
        " messages already accepted by a provider. For a bound owned Instantly campaign,"
        " pause/stop also requests its supported provider pause and reports the actual receipt."
        " Resume permits Atlas work; provider reactivation must verify its current content and"
        " scope first.\n"
        "Not for one person's assessment or draft (UpdateCampaignPerson) or a reply"
        " (UpdateCampaignReply). Returns the campaign as saved, with its new revision.",
        "parameters": {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": ["create", "revise", "pause", "resume", "stop"],
                    "description": "Required. create a campaign's plan, revise it, or pause,"
                    " resume or stop its remaining work.",
                },
                "campaign_id": {
                    "type": "string",
                    "description": "The campaign's id. Required except for create.",
                },
                "expected_revision": {
                    "type": "integer",
                    "minimum": 1,
                    "description": "The campaign's revision as ReadCampaign gave it. Required"
                    " except for create.",
                },
                "changes": {
                    **plan_schema(changes=True),
                    "description": "For revise: only the plan fields that change.",
                },
                "plan": {**plan_schema(), "description": "Required for create: the whole plan."},
            },
            "required": ["action"],
            "additionalProperties": False,
        },
    },
    update_campaign,
    namespace="atlas",
    step=("update", "the campaign"),
    effects=Effects(scope_checked=True, acts=True, made_or_sent=True),
)
