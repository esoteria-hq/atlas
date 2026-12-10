"""Pause, resume or Stop remaining Atlas campaign work with current task and plan revision
fences: UpdateCampaign's pause, resume and stop (`campaigns`)."""

import json
from dataclasses import asdict

from atlas.store import campaigns
from atlas.tools.campaign_provider_control import pause
from atlas.tools.registry import JsonObject, ToolContext, tool_error


async def manage(args: JsonObject, context: ToolContext) -> str:
    try:
        if context.run_state.task is None or type(args.get("expected_revision")) is not int:
            raise ValueError("Read the current campaign revision in an active task.")
        saved = campaigns.control(
            context.database,
            context.run_state.task,
            str(args.get("campaign_id", "")),
            args["expected_revision"],
            str(args.get("action", "")),
            context.run_state.instruction_revision,
            now=context.clock().timestamp(),
        )
        result = await pause(saved.id, context) if args.get("action") in {"pause", "stop"} else None
        return json.dumps(
            {
                "campaign": asdict(saved),
                "provider_control": result,
                "message": "Updated remaining Atlas campaign work. "
                "Already accepted provider messages remain in history.",
            }
        )
    except (ValueError, TypeError) as error:
        return tool_error(str(error))
