"""The `HandbackObservation` tool for warm Open-item workers."""

from pydantic import BaseModel, ConfigDict, Field

from atlas import config
from atlas.tools.registry import (
    InARun,
    JsonObject,
    ToolContext,
    register,
    schema_from_model,
    tool_error,
)


class HandbackObservationParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: str = Field(
        min_length=1,
        max_length=500,
        description="Required. Why this observation does not belong to the current Open item.",
    )
    new_topic_summary: str = Field(
        min_length=1,
        max_length=500,
        description="Required. Short summary of the separate topic or request to triage freshly.",
    )
    also_relevant_to_current_item: bool = Field(
        default=False,
        description=(
            "True if part of the message also updates the current Open item; false if the "
            "entire message is about the separate topic."
        ),
    )


SCHEMA: JsonObject = schema_from_model(
    "Release an out-of-scope follow-up message back to fresh ambient triage when a reply on "
    "your current Open item's thread is actually about an unrelated topic, separate deal, or "
    "different obligation. Do NOT call this for on-topic updates, price/date amendments, "
    "questions, or escalations on your current Open item. When called with "
    "also_relevant_to_current_item=false, finish quietly after handing back so the fresh "
    "ambient triage handles the separate topic cleanly.",
    HandbackObservationParams,
)


async def handback_observation(args: JsonObject, context: ToolContext) -> str:
    if context.decision.routine_control is None:
        return tool_error("Handing back an observation is unavailable on this surface.")
    return await context.decision.routine_control("HandbackObservation", args, context)


register(
    "HandbackObservation",
    SCHEMA,
    handback_observation,
    namespace="atlas",
    step=("start", "fresh triage for a separate message"),
    check_fn=config.warm_open_items_enabled,
    in_a_run=InARun(keeps_records=True),
)
