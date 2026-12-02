"""Ground reply triage and unsent response preparation in retained conversation evidence; an
opt-out removes the person from every owned provider queue at once; failures pause and retry
(`connections.campaign_opt_outs`)."""

import json
from dataclasses import replace

from atlas.campaign_types import words
from atlas.connections.campaign_opt_outs import suppress
from atlas.store import campaign_replies, campaigns
from atlas.tools.campaign_skills import versions
from atlas.tools.connected import using
from atlas.tools.registry import Effects, JsonObject, ToolContext, register, tool_error


async def reply(args: JsonObject, context: ToolContext) -> str:
    try:
        saved = campaigns.find(context.database, str(args.get("campaign_id", "")))
        if saved is None or context.task is None:
            raise ValueError("Choose an existing campaign in an active task.")
        saved = replace(saved, skill_versions=versions(saved.plan, context))
        event_id = words(args, "event_id", 200, required=True)
        if args.get("action") == "read":
            return json.dumps(campaign_replies.read(context.database, saved, event_id))
        if args.get("action") == "triage":
            campaign_replies.triage(
                context.database,
                saved,
                event_id,
                words(args, "category", 40, required=True),
                words(args, "quote", 2000, required=True),
                words(args, "reason", 2000, required=True),
                context.task,
                context.instruction_revision,
                now=context.clock().timestamp(),
            )
            message = "Retained sourced Atlas reply assessment; no response sent."
            if args.get("category") == "opt_out":
                sender = campaign_replies.event(context.database, saved.id, event_id)
                left = await suppress(
                    sender["reply_sender"], using(context), source_campaign=saved.id
                )
                if left:
                    named = ", ".join(f"“{name}”" for name in left)
                    message += f" They opted out, so Atlas took them out of {named} too."
            return json.dumps({"saved": True, "event_id": event_id, "message": message})
        if args.get("action") != "draft":
            raise ValueError("Choose triage or draft.")
        draft = campaign_replies.draft(
            context.database,
            saved,
            event_id,
            words(args, "subject", 1000, required=True),
            words(args, "body", 20000, required=True),
            context.task,
            context.instruction_revision,
            now=context.clock().timestamp(),
        )
        return json.dumps(
            {
                "draft": draft,
                "message": "Retained private response draft, not sent. "
                "The initial sequence grants no additional reply-sending authority.",
            }
        )
    except (ValueError, TypeError) as error:
        return tool_error(str(error))


register(
    "UpdateCampaignReply",
    {
        "description": "Triage an actual retained campaign reply with its exact "
        "quote, or retain a private "
        "response draft in the current voice. Classifications are Atlas "
        "judgments. Opt-out means an "
        "explicit request to stop contact, not merely an objection or no "
        "interest. Unclear intent remains "
        "unclear. An opt-out leaves the exact sender out; no further draft is "
        "allowed. Never invent prices, "
        "guarantees or commitments; consult seller-context and identify "
        "unsupported decisions. Nothing "
        "sends, including after campaign Stop; independently requested responses "
        "use current sending scope. Not for a person's first message (UpdateCampaignPerson). "
        "Returns, for read, the reply with its saved assessment and draft; for triage or draft, "
        "what was saved.",
        "parameters": {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": ["read", "triage", "draft"],
                    "description": (
                        "Required. read the reply, triage it, or draft a private response."
                    ),
                },
                "campaign_id": {
                    "type": "string",
                    "description": "Required. The campaign's id.",
                },
                "event_id": {
                    "type": "string",
                    "description": "Required. The reply's event id.",
                },
                "category": {
                    "type": "string",
                    "enum": list(campaign_replies.CATEGORIES),
                    "description": "For triage: what the reply is.",
                },
                "quote": {
                    "type": "string",
                    "description": "For triage: the reply's exact words the category rests on.",
                },
                "reason": {
                    "type": "string",
                    "description": "For triage: why, in a sentence.",
                },
                "subject": {
                    "type": "string",
                    "description": "For draft: the subject line.",
                },
                "body": {
                    "type": "string",
                    "description": "For draft: the response.",
                },
            },
            "required": ["action", "campaign_id", "event_id"],
            "additionalProperties": False,
        },
    },
    reply,
    namespace="atlas",
    step=("prepare", "a campaign reply"),
    effects=Effects(scope_checked=True, acts=True, made_or_sent=True),
)
