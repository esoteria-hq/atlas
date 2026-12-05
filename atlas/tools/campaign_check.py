"""Reconcile owned campaign mailbox messages through authenticated connected provider reads; a
campaign in the rep's Atlas-supplied workspace is checked in Atlas's words, never its supplier's
name."""

import json
from dataclasses import asdict, replace

import httpx

from atlas.connections import mail, mail_reading
from atlas.connections.campaign_threads import record_replies
from atlas.connections.reach import NotConnected, Reach, reach_by_id
from atlas.integrations.errors import ProviderError
from atlas.store import campaign_events, campaign_providers, campaigns
from atlas.store.connections import find_connection
from atlas.supplier_words import unnamed
from atlas.text_security import redact
from atlas.tools.campaign_provider_check import check as provider_check
from atlas.tools.connected import using
from atlas.tools.registry import Effects, JsonObject, ToolContext, register, tool_error


async def check(args: JsonObject, context: ToolContext) -> str:
    answer = await _checked(args, context)
    bound = campaign_providers.find(context.database, str(args.get("campaign_id", "")))
    workspace = find_connection(context.database, bound["connection_id"]) if bound else None
    # Checked in Atlas's own workspace: the answer never names its supplier.
    return unnamed(answer) if workspace and workspace.atlas_supplied else answer


async def _checked(args: JsonObject, context: ToolContext) -> str:
    try:
        campaign = campaigns.find(context.database, str(args.get("campaign_id", "")))
        provider = campaign_providers.find(context.database, campaign.id) if campaign else None
        if campaign is None or provider is None and "ReadEmailThread" not in context.offered:
            raise ValueError("Select a campaign with permitted connected mailbox reads.")
        changed, gaps = (
            await provider_check(campaign.id, context) if provider else (False, list[str]())
        )
        offset = args.get("offset", 0)
        if type(offset) is not int or offset < 0:
            raise ValueError("Use a nonnegative check offset.")
        messages = context.database.execute(
            "SELECT m.operation_id,m.connection_id,m.email,o.result_json "
            "FROM campaign_messages m JOIN campaign_operations o ON o.id=m.operation_id "
            "WHERE m.campaign_id=? ORDER BY m.created_at,m.operation_id LIMIT 101 OFFSET ?",
            (campaign.id, offset),
        ).fetchall()
        for operation_id, connection_id, email, result_json in messages[:100]:
            result: JsonObject = json.loads(result_json) if result_json else {}
            source: JsonObject = result.get("source") or {}
            result_id = result.get("result_id")
            if (
                result.get("status") != "sent"
                or source.get("connection_id") != connection_id
                or not isinstance(result_id, str)
                or not result_id
            ):
                gaps.append(
                    operation_id
                    + ": no confirmed provider message identity; reconcile the receipt."
                )
                continue
            reach = reach_by_id(using(context), connection_id)
            if reach is None or not mail_reading.readable(reach):
                gaps.append(operation_id + ": selected mailbox access is unavailable.")
                continue
            try:
                changed |= await _poll(campaign.id, operation_id, email, result_id, reach, context)
            except (ProviderError, httpx.HTTPError, ValueError) as error:
                gaps.append(operation_id + ": " + redact(str(error))[:500])
        from atlas.tools.campaign_crm_sync import sync

        # A check keeps its campaign's selected CRM current, in a routine too, whose own tools
        # never include CRM changes; each write still passes its own scope check
        # (docs/adr/2026-10-14-campaign-activity-keeps-the-selected-crm-current.md).
        recording = replace(
            context, offered=context.offered | {"RecordCampaignInCrm", "EditCrmRecord"}
        )
        crm_sync = json.loads(await sync({"campaign_id": campaign.id}, recording))
        changed |= campaigns.finish_if_done(
            context.database, campaign.id, now=context.clock().timestamp()
        )
        fresh = campaigns.find(context.database, campaign.id)
        assert fresh is not None
        return json.dumps(
            {
                "campaign": asdict(fresh),
                "crm_sync": crm_sync,
                "events": campaign_events.list_events(context.database, campaign.id),
                "changed": changed or bool(crm_sync.get("updated")),
                "gaps": gaps,
                "next_offset": offset + 100 if len(messages) > 100 else None,
                "incomplete": len(messages) > 100 or bool(gaps) or bool(crm_sync.get("incomplete")),
                "message": "Checked current owned mailbox outcomes; unchanged "
                "evidence creates no new event. "
                "Provider acceptance, observed sent mail and delivery remain distinct.",
            }
        )
    except (ValueError, TypeError, NotConnected) as error:
        return tool_error(str(error))


async def confirm_sent(
    campaign_id: str, receipt: JsonObject, email: str, connection_id: str, context: ToolContext
) -> JsonObject:
    """Observe the exact accepted send; CRM failure never alters or repeats its send receipt."""
    from atlas.tools.campaign_crm_sync import sync

    try:
        result: JsonObject = receipt.get("result") or {}
        reach = reach_by_id(using(context), connection_id)
        if (
            reach is None
            or not mail_reading.readable(reach)
            or "ReadEmailThread" not in context.offered
        ):
            raise ValueError(
                "Mailbox observation is unavailable; the accepted send remains retained."
            )
        if not result.get("result_id"):
            raise ValueError(
                "No exact provider send identity; do not invent an event or repeat sending."
            )
        await _poll(
            campaign_id, receipt["operation_id"], email, result["result_id"], reach, context
        )
        return json.loads(await sync({"campaign_id": campaign_id}, context))
    except (ValueError, TypeError, NotConnected, ProviderError, httpx.HTTPError) as error:
        return {"incomplete": True, "error": str(error)}


async def _poll(
    campaign_id: str,
    operation_id: str,
    email: str,
    result_id: str,
    reach: Reach,
    context: ToolContext,
) -> bool:
    headers = await mail_reading.message(reach, result_id)
    if headers is None or headers.provider_id != result_id or headers.sender is None:
        raise ValueError("The provider could not confirm the exact sent message.")
    if headers.sender.address.casefold() != reach.account.casefold() or email.casefold() not in {
        address.address.casefold() for address in headers.to
    }:
        raise ValueError("The observed message does not match this owned sender and recipient.")
    thread = await mail.read_thread(reach, headers.thread_id)
    if thread.thread_id != headers.thread_id:
        raise ValueError("The provider returned a different thread.")
    sent_message = next(
        (message for message in thread.messages if message.message_id == result_id), None
    )
    changed = campaign_events.record(
        context.database,
        campaign_id=campaign_id,
        operation_id=operation_id,
        connection_id=reach.connection.id,
        external_id=result_id,
        kind="sent",
        thread_id=headers.thread_id,
        occurred_at=str(headers.received),
        evidence={
            "provider": reach.connection.provider,
            "kind": "authenticated provider message read",
            "headers": asdict(headers),
            "text": redact(sent_message.text)[:20000] if sent_message else "",
        },
        now=context.clock().timestamp(),
    )
    changed |= await record_replies(
        context.database,
        campaign_id,
        operation_id,
        thread,
        reach,
        now=context.clock().timestamp(),
    )
    return changed


register(
    "CheckCampaignMailbox",
    {
        "description": "Check up to 100 owned campaign mailbox messages using "
        "authenticated provider reads. "
        "Deduplicate actual sent/reply events and stop owned follow-ups after a "
        "reply. No event is accepted "
        "from model arguments. Delivery remains unknown without actual delivery "
        "evidence. Missing access "
        "and uncertain identities stay incomplete; never repeat a send to repair "
        "logging. Use the goal's routine (routine, with its goal) for bounded future "
        "checks, and UpdateRoutineProgress for "
        "quiet unchanged outcomes. Not for the CRM records alone (RecordCampaignInCrm). Returns "
        "the campaign, its sent and reply events, its CRM sync, whether anything changed, gaps "
        "and next_offset.",
        "parameters": {
            "type": "object",
            "properties": {
                "campaign_id": {
                    "type": "string",
                    "description": "Required. The campaign's id.",
                },
                "offset": {
                    "type": "integer",
                    "minimum": 0,
                    "description": "Where to start in the mailbox's messages; default 0.",
                },
            },
            "required": ["campaign_id"],
            "additionalProperties": False,
        },
    },
    check,
    namespace="atlas",
    step=("check", "campaign replies and progress"),
    status="mail",
    effects=Effects(scope_checked=True),
    from_others=True,
)
