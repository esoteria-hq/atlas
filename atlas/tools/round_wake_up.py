"""The `StartWakeUp` tool."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from atlas.tools.registry import (
    InARun,
    JsonObject,
    ToolContext,
    register,
    schema_from_model,
    tool_error,
)

NO_AREA = "none"


class WakeUpSourceParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    connection_id: str | None = Field(
        default=None, description="The connection you read it through."
    )
    product: str | None = Field(
        default=None,
        description="The product you read, as your first message named it.",
    )
    record: str = Field(
        min_length=1,
        description="The record's id or link, as your tool gave it.",
    )


class StartWakeUpParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    open_item: str = Field(
        min_length=1,
        description="Required. The Open item's id, as UpdateOpenItems read lists it.",
    )
    why: str = Field(
        min_length=1,
        description="Required. Why it needs work now, in one sentence.",
    )
    sources: list[WakeUpSourceParams] | None = Field(
        default=None,
        description=(
            "What you read for it, by connection_id, product and record; empty when "
            "nothing you read names it."
        ),
    )
    area: Literal["make", "sales", "marketing", "finance", "operations", "none"] = Field(
        default=NO_AREA,
        description=(
            "The work area whose check found this (a standing check your first "
            'message lists as "their Marketing area\'s check" is "marketing"), so what '
            "the Wake-up brings shows on that area's page; none for any other finding."
        ),
    )


SCHEMA: JsonObject = schema_from_model(
    "Start a Wake-up for an Open item that needs work now: a full run that takes a fresh "
    "look at what you read, does the work it may and brings its card to the user. Name the "
    "item by its id, say why now in one sentence, and name what you read for it as your "
    "tools gave it. From the tidy-up, for an item whose card on Home is out of date, why says "
    "what changed: the Wake-up redoes the card, and its card replaces the old one; never for "
    "a card holding a draft that waits for the user's yes, which is withdrawn first when its "
    "source changed what the draft says. Not for an "
    "item whose work waits on the user: its card is in front of them. Returns started, "
    "saying it waits when other work on the item or the same record is running (it starts "
    "once that ends and sees what it did); or refused with the reason, such as the item's "
    "work waiting on the user, a start for it already this run, or the item closed, paused "
    "or stopped.",
    StartWakeUpParams,
)


async def start_wake_up(args: JsonObject, context: ToolContext) -> str:
    if context.decision.routine_control is None:
        return tool_error("Starting a Wake-up is unavailable on this surface.")
    return await context.decision.routine_control("StartWakeUp", args, context)


register(
    "StartWakeUp",
    SCHEMA,
    start_wake_up,
    namespace="atlas",
    step=("start", "looking into something you have going on"),
    in_a_run=InARun(progress=True),
)
