"""Prepare evidence-backed qualification and message drafts within the current campaign revision."""

import json
from dataclasses import asdict
from typing import Any

from atlas.campaign_types import Campaign, strings, words
from atlas.store import campaign_progress, campaign_work, campaigns
from atlas.store.prospects import ProspectRow
from atlas.tools.campaign_skills import unchanged
from atlas.tools.registry import Effects, JsonObject, ToolContext, register, tool_error


def prepare(args: JsonObject, context: ToolContext) -> str:
    try:
        if set(args) - {
            "action",
            "campaign_id",
            "expected_revision",
            "person_id",
            "qualifies",
            "reason",
            "evidence",
            "subject",
            "body",
            "sequence_step_id",
        }:
            raise ValueError("Use only the declared preparation fields.")
        saved = campaigns.find(context.database, str(args.get("campaign_id", "")))
        if saved is None or context.task is None:
            raise ValueError("An active task must select an existing campaign.")
        if (
            type(args.get("expected_revision")) is not int
            or args["expected_revision"] != saved.revision
        ):
            raise ValueError("Campaign revision changed; read the current plan.")
        unchanged(saved, context)
        row = next(
            (
                row
                for row in campaign_progress.people(context.database, saved.plan, saved.id)
                if f"{saved.plan.prospect_list_id}:{row.row}" == args.get("person_id")
            ),
            None,
        )
        if row is None:
            raise ValueError("Choose a current, unexcluded campaign person.")
        if args.get("action") == "assess":
            requirement = "qualification"
            value, evidence = _assessment(args, saved, row)
        elif args.get("action") == "draft":
            requirement = "draft"
            value, evidence = _draft(args, saved, row, context)
        else:
            raise ValueError("Choose assess or draft.")
        campaign_work.save(
            context.database,
            saved,
            row,
            requirement,
            value,
            evidence,
            context.task,
            context.instruction_revision,
            now=context.clock().timestamp(),
        )
        return json.dumps(
            {
                "saved": True,
                "campaign_id": saved.id,
                "person_id": args["person_id"],
                "requirement": requirement,
                "message": "Prepared campaign work retained; nothing sent.",
            }
        )
    except (ValueError, TypeError) as error:
        return tool_error(str(error))


def _assessment(
    args: JsonObject, saved: Campaign, row: ProspectRow
) -> tuple[JsonObject, JsonObject]:
    if "qualification" not in saved.plan.requirements or type(args.get("qualifies")) is not bool:
        raise ValueError("This campaign needs qualification and a boolean assessment.")
    names = strings(args.get("evidence", []), 8, 40)
    actual: dict[str, Any] = {
        key: getattr(row.prospect, key) for key in ("title", "company", "place", "website")
    }
    actual["research"] = asdict(row.research) if row.research else None
    if not names or any(name not in actual or not actual[name] for name in names):
        raise ValueError(
            "Support the assessment with available title, company, place, "
            "website or research evidence."
        )
    value = {
        "qualifies": args["qualifies"],
        "reason": words(args, "reason", 2000, required=True),
        "kind": "Atlas assessment",
    }
    evidence = {name: actual[name] for name in names}
    return value, evidence


def _draft(
    args: JsonObject, saved: Campaign, row: ProspectRow, context: ToolContext
) -> tuple[JsonObject, JsonObject]:
    if "draft" not in saved.plan.requirements or saved.plan.mode == "research":
        raise ValueError("Drafting is outside this campaign's required work.")
    assessed = campaign_work.prepared(context.database, saved.id, saved.plan, row, "qualification")
    if "qualification" in saved.plan.requirements and (
        not assessed or assessed["value"].get("qualifies") is not True
    ):
        raise ValueError("Qualify this person from current evidence before drafting outreach.")
    step_id = str(
        args.get("sequence_step_id") or (saved.plan.sequence[0].id if saved.plan.sequence else "")
    )
    if step_id and not any(step.id == step_id for step in saved.plan.sequence):
        raise ValueError("Choose a sequence step from the current plan.")
    value = {
        "sequence_step_id": step_id,
        "subject": words(args, "subject", 1000),
        "body": words(args, "body", 20000, required=True),
        "kind": "Prepared draft",
    }
    evidence = {"prospect": asdict(row.prospect), "assessment": assessed}
    return value, evidence


register(
    "UpdateCampaignPerson",
    {
        "description": "Retain a sourced Atlas fit assessment or an unsent "
        "personalized draft for one "
        "current campaign person. Assessments are judgments, not new "
        "supplier facts. Name available "
        "evidence fields; unsupported claims are refused. Read the current revision and person ID "
        "from ReadCampaign. Local style corrections invalidate "
        "affected drafts without repeating "
        "accepted research or contact lookups. No sending or permanent preference change occurs. "
        "Not for a reply someone sent (UpdateCampaignReply). Returns the person and the "
        "requirement saved.",
        "parameters": {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": ["assess", "draft"],
                    "description": (
                        "Required. assess to keep a fit assessment, draft to keep an unsent "
                        "message."
                    ),
                },
                "campaign_id": {
                    "type": "string",
                    "description": "Required. The campaign's id.",
                },
                "expected_revision": {
                    "type": "integer",
                    "minimum": 1,
                    "description": "Required. The campaign's revision as ReadCampaign gave it.",
                },
                "person_id": {
                    "type": "string",
                    "description": "Required. The person, from ReadCampaign.",
                },
                "qualifies": {
                    "type": "boolean",
                    "description": "For assess: whether the person fits the campaign.",
                },
                "reason": {
                    "type": "string",
                    "description": "For assess: why, from the evidence.",
                },
                "evidence": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "For assess: the evidence fields the judgment rests on.",
                },
                "sequence_step_id": {
                    "type": "string",
                    "description": "For draft: the sequence step the message is for.",
                },
                "subject": {
                    "type": "string",
                    "description": "For draft: the subject line.",
                },
                "body": {
                    "type": "string",
                    "description": "For draft: the message.",
                },
            },
            "required": ["action", "campaign_id", "expected_revision", "person_id"],
            "additionalProperties": False,
        },
    },
    prepare,
    namespace="atlas",
    step=("prepare", "campaign outreach"),
    effects=Effects(scope_checked=True, acts=True, made_or_sent=True),
)
