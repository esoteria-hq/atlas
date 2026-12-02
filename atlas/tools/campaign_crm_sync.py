"""Reconcile observed campaign activity in the selected CRM independently of outreach."""

import json
from typing import Any

import httpx

from atlas.connections import crm_changes
from atlas.connections.reach import NotConnected, Reach
from atlas.integrations.errors import ProviderError
from atlas.store import campaign_crm, campaign_crm_people, campaigns
from atlas.tools.campaign_crm_contacts import ensure
from atlas.tools.campaign_log import log
from atlas.tools.connected import reachable_from
from atlas.tools.registry import Account, Effects, JsonObject, ToolContext, register, tool_error


async def sync(args: JsonObject, context: ToolContext) -> str:
    try:
        campaign = campaigns.find(context.database, str(args.get("campaign_id", "")))
        if campaign is None or context.task is None:
            raise ValueError("Choose a retained campaign in an active task.")
        if not campaign.plan.crm_sync or not campaign.plan.crm_connection_id:
            return json.dumps({"status": "not_configured", "incomplete": False, "updated": 0})
        if not {"EditCrmRecord", "RecordCampaignInCrm"} <= context.offered:
            raise ValueError(
                "This task needs the selected CRM connection and record-keeping tools."
            )
        selected = [
            reach
            for reach in reachable_from(context, None)
            if reach.connection.id == campaign.plan.crm_connection_id
            and crm_changes.changeable(reach)
        ]
        if len(selected) != 1:
            raise ValueError("The selected CRM is unavailable; local activity remains retained.")
        reach = selected[0]
        retry_failed = args.get("retry_failed", False)
        if type(retry_failed) is not bool:
            raise ValueError("retry_failed must be true or false; unknown writes never retry.")
        await _authorize_sync(campaign.id, reach, retry_failed, context)

        updated, processed, gaps = 0, 0, list[Any]()
        events = campaign_crm.events(context.database, campaign.id, reach.connection.id)
        for event in events:
            people, missing = campaign_crm_people.participants(context.database, campaign, event)
            gaps.extend(missing)
            event_failed = bool(missing)
            for email, fields in people.items():
                if campaign_crm.completed(
                    context.database, event["id"], reach.connection.id, email
                ):
                    continue
                if processed >= 100:
                    return json.dumps(
                        {
                            "status": "incomplete",
                            "updated": updated,
                            "gaps": gaps,
                            "incomplete": True,
                            "more": True,
                        }
                    )
                processed += 1
                result = await _event(
                    campaign.id, event, fields, reach, context, retry_failed=retry_failed
                )
                campaign_crm.mark(
                    context.database,
                    event["id"],
                    reach.connection.id,
                    email,
                    result,
                    now=context.clock().timestamp(),
                )
                if result.get("status") == "completed":
                    updated += 1
                else:
                    event_failed = True
                    gaps.append({"event_id": event["id"], "email": email, **result})
            campaign_crm.mark(
                context.database,
                event["id"],
                reach.connection.id,
                "*",
                {
                    "status": "failed" if event_failed else "completed",
                    "error": "CRM updates need attention" if event_failed else "",
                },
                now=context.clock().timestamp(),
            )
        return json.dumps(
            {
                "status": "incomplete" if gaps else "completed",
                "updated": updated,
                "gaps": gaps,
                "incomplete": bool(gaps),
                "more": False,
            }
        )
    except (ValueError, TypeError, NotConnected, ProviderError, httpx.HTTPError) as error:
        return tool_error(str(error), incomplete=True)


async def _authorize_sync(
    campaign_id: str, reach: Reach, retry_failed: bool, context: ToolContext
) -> None:
    if context.authorize is None:
        raise ValueError("Current requested CRM synchronization scope is required.")
    decision = await context.authorize(
        "RecordCampaignInCrm",
        {
            "campaign_id": campaign_id,
            "connection_id": reach.connection.id,
            "account": reach.account,
            "retry_failed": retry_failed,
            "effect": "Read current CRM contact identities and reconcile actual campaign activity; "
            "writes are separately checked against the exact requested scope.",
        },
        context,
    )
    if isinstance(decision, str) or decision is True:
        raise ValueError(
            str(decision)
            if isinstance(decision, str)
            else "CRM synchronization needs current requested scope."
        )


async def _event(
    campaign_id: str,
    event: dict[str, Any],
    fields: dict[str, str],
    reach: Reach,
    context: ToolContext,
    *,
    retry_failed: bool = False,
) -> JsonObject:
    try:
        campaign = campaigns.find(context.database, campaign_id)
        assert campaign is not None
        if not campaign.plan.crm_sync or campaign.plan.crm_connection_id != reach.connection.id:
            raise ValueError("The campaign CRM selection changed; read its current plan.")
        contact = await ensure(campaign, fields, reach, context, retry_failed=retry_failed)
        if contact.get("status") != "completed":
            return contact
        result = json.loads(
            await log(
                {
                    "campaign_id": campaign_id,
                    "event_id": event["id"],
                    "connection_id": reach.connection.id,
                    "person_email": fields["email"],
                },
                context,
            )
        )
        if retry_failed and result.get("status") == "failed" and result.get("operation_id"):
            from atlas.tools.campaign_retry import retry

            return json.loads(await retry({"operation_id": result["operation_id"]}, context))
        return result
    except (ValueError, TypeError, ProviderError, httpx.HTTPError) as error:
        return {"status": "failed", "error": str(error)}


register(
    "RecordCampaignInCrm",
    {
        "description": "Reconcile observed campaign sends/replies into its selected native CRM. "
        "Resolve exact email identities first; create a missing contact only under current scope. "
        "Keep delegated senders separate. Record each event/contact once with durable receipts. "
        "Failures remain visible without repeating sends; unknown writes never replay. "
        "Future checks use the same admitted campaign/CRM accounts and routine scheduler. Not "
        "for one event's note alone (CreateCampaignCrmNote). Returns whether the sync completed, "
        "how many records it updated, its gaps and whether more remain.",
        "parameters": {
            "type": "object",
            "properties": {
                "campaign_id": {
                    "type": "string",
                    "description": "Required. The campaign's id.",
                },
                "retry_failed": {
                    "type": "boolean",
                    "description": "true to try again the events that failed to record before.",
                },
            },
            "required": ["campaign_id"],
            "additionalProperties": False,
        },
    },
    sync,
    needs=Account("crm"),
    namespace="atlas",
    step=("record", "campaign contacts and activity in the CRM"),
    effects=Effects(scope_checked=True, acts=True, made_or_sent=True),
    row=None,
)
