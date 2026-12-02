"""Record requested actual campaign events against existing connected CRM contacts once."""

import json
from datetime import UTC, datetime

from atlas.connections import crm_changes
from atlas.store import campaign_crm, campaign_crm_people, campaign_operations, campaigns
from atlas.store.rolodex_people import page_for_address
from atlas.text_security import redact
from atlas.tools.campaign_execution import displayed, run
from atlas.tools.connected import reachable_from
from atlas.tools.registry import Account, Effects, JsonObject, ToolContext, register, tool_error


async def log(args: JsonObject, context: ToolContext) -> str:
    try:
        campaign = campaigns.find(context.database, str(args.get("campaign_id", "")))
        if campaign is None or context.task is None or "EditCrmRecord" not in context.offered:
            raise ValueError(
                "Choose a campaign with permitted CRM record-keeping; local "
                "outcomes remain retained."
            )
        event_id = str(args.get("event_id", ""))
        row = context.database.execute(
            "SELECT email,kind,occurred_at,evidence_json FROM campaign_events "
            "WHERE campaign_id=? AND id=?",
            (campaign.id, event_id),
        ).fetchone()
        if row is None:
            raise ValueError(
                "Choose an actual retained campaign event; acceptance alone is "
                "not a confirmed send."
            )
        evidence: JsonObject = json.loads(row[3])
        people, _ = campaign_crm_people.participants(
            context.database,
            campaign,
            {"id": event_id, "email": row[0], "kind": row[1], "evidence": evidence},
        )
        email = str(args.get("person_email", row[0])).casefold()
        if email not in people:
            raise ValueError("Choose an actual observed participant of this campaign event.")
        page = page_for_address(email)
        if page is None:
            raise ValueError(
                "Read this existing contact into the Rolodex before CRM logging; "
                "never invent a duplicate contact."
            )
        if not campaign.plan.crm_sync:
            raise ValueError(
                "CRM recording is turned off for this campaign; turn it on in its plan first."
            )
        named = args.get("connection_id")
        selected = campaign.plan.crm_connection_id
        if selected and named is not None and named != selected:
            raise ValueError(
                "This campaign records its activity in its selected CRM; log it there or change "
                "the plan's CRM first."
            )
        named = selected or named
        eligible = [
            reach
            for reach in reachable_from(context, None)
            if crm_changes.changeable(reach) and (named is None or reach.connection.id == named)
        ]
        if len(eligible) != 1:
            raise ValueError(
                "Choose one available connected CRM account. Local campaign "
                "history remains retained."
            )
        reach = eligible[0]
        subject = evidence.get("subject") or evidence.get("headers", {}).get("subject", "")
        occurred = row[2]
        if row[1] == "sent" and occurred.replace(".", "", 1).isdigit():
            occurred = datetime.fromtimestamp(float(occurred), UTC).isoformat()
        sender_header: JsonObject = evidence.get("headers", {}).get("sender") or {}
        sender = str(evidence.get("from") or sender_header.get("address") or "")
        note = (
            f"Atlas campaign: {campaign.plan.name}. Observed {row[1]} for original lead {row[0]} "
            f"at {occurred}. Subject: {subject}. "
            f"Actual sender: {sender}. "
            f"Event: {event_id}. Source connection: {evidence.get('provider', '')}. "
            f"Observed text (up to 4,000 characters): {str(evidence.get('text', ''))[:4000]}"
        )
        suffix = ":" + email if email != row[0].casefold() else ""
        legacy = campaign_operations.previous_identity(
            context.database,
            campaign.id,
            "EditCrmRecord",
            "crm-log:" + event_id + ":" + reach.connection.id + suffix,
        )
        if legacy:
            return json.dumps(displayed(legacy, context))
        arguments = {"record": page.path, "crm": reach.connection.id, "note": redact(note)}
        result = await run(
            campaign,
            "EditCrmRecord",
            arguments,
            ("crm",),
            reach.connection.id,
            context,
            identity="crm-log:"
            + event_id
            + ":"
            + campaign_crm.account_key(context.database, reach.connection.id)
            + suffix,
            historical=True,
        )
        return json.dumps(result)
    except (ValueError, TypeError) as error:
        return tool_error(str(error))


register(
    "CreateCampaignCrmNote",
    {
        "description": "Log one actual retained campaign event as a note against "
        "an actual event participant’s existing CRM-linked "
        "person. Uses the requested selected native HubSpot/Salesforce/Pipedrive "
        "account and existing "
        "validation/read-back; no contact is created. This is separate requested "
        "record-keeping, including "
        "after campaign Stop. Event/account receipts prevent duplicate notes "
        "across chats. Missing CRM "
        "access or logging failure retains local outcomes and never repeats a "
        "send. Other connected CRMs "
        "use their discovered supported operations; do not invent record identities or endpoints. "
        "Not for a note that failed before (RetryCampaignCrmNote). Returns the note's operation "
        "id, its status and the CRM's result.",
        "parameters": {
            "type": "object",
            "properties": {
                "campaign_id": {
                    "type": "string",
                    "description": "Required. The campaign's id.",
                },
                "event_id": {
                    "type": "string",
                    "description": (
                        "Required. The retained campaign event to log, as ReadCampaign or "
                        "CheckCampaignMailbox gave it."
                    ),
                },
                "connection_id": {
                    "type": "string",
                    "description": "The CRM account to log it in, when the user connected several.",
                },
                "person_email": {
                    "type": "string",
                    "description": "The event participant's email, when the event has several.",
                },
            },
            "required": ["campaign_id", "event_id"],
            "additionalProperties": False,
        },
    },
    log,
    needs=Account("crm"),
    namespace="atlas",
    step=("record", "campaign activity in the CRM"),
    effects=Effects(scope_checked=True, acts=True, made_or_sent=True),
    row=None,
)
