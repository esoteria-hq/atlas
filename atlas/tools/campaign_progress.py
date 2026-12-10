"""Read current campaign requirements and evidence without repeating connector work."""

import json
from dataclasses import asdict

from pydantic import BaseModel, ConfigDict, Field

from atlas.store import campaign_progress, campaigns
from atlas.tools.registry import (
    JsonObject,
    ToolContext,
    register,
    schema_from_model,
    tool_error,
)


def progress(args: JsonObject, context: ToolContext) -> str:
    try:
        if set(args) - {"campaign_id", "offset", "limit"}:
            raise ValueError("Use only campaign_id, offset and limit.")
        saved = campaigns.find(context.database, str(args.get("campaign_id", "")))
        if saved is None:
            raise ValueError("That campaign does not exist.")
        offset, limit = args.get("offset", 0), args.get("limit", 50)
        if type(offset) is not int or offset < 0 or type(limit) is not int or not 1 <= limit <= 50:
            raise ValueError("Use a nonnegative offset and a page size from 1 to 50.")
        selected = campaign_progress.people(context.database, saved.plan, saved.id)
        return json.dumps(
            {
                "campaign": asdict(saved),
                "total": len(selected),
                "offset": offset,
                "next_offset": offset + limit if offset + limit < len(selected) else None,
                "people": [
                    campaign_progress.checklist(row, saved.plan, context.database, saved.id)
                    for row in selected[offset : offset + limit]
                ],
                "message": "Read current campaign requirements and retained evidence. "
                "Missing results remain outstanding.",
            }
        )
    except (ValueError, TypeError) as error:
        return tool_error(str(error))


class ReadCampaignParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    campaign_id: str = Field(description="Required. The campaign's id.")
    offset: int | None = Field(
        default=None,
        ge=0,
        description="The first person to show; default 0.",
    )
    limit: int | None = Field(
        default=None,
        ge=1,
        le=50,
        description="How many people, up to 50.",
    )


register(
    "ReadCampaign",
    schema_from_model(
        "Read one campaign's current plan and each person's "
        "outstanding requirements. "
        "Reuse completed sourced results; do not repeat email/verification/research merely because "
        "another step is missing. Email presence never establishes "
        "verification, and research never "
        "by itself proves fit. Current global and campaign exclusions and requested count apply. "
        "Not for past campaigns' outcomes (SearchCampaignOutcomes). Returns the campaign, a page "
        "of its people each with what they still need, and next_offset.",
        ReadCampaignParams,
    ),
    progress,
    namespace="atlas",
    step=("check", "campaign progress"),
    status="reading",
    from_others=True,
)
