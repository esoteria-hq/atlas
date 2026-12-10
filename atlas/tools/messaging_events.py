"""Read durable messaging evidence only from a connection permitted in this run."""

import json
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from atlas.source_refs import record_source
from atlas.store import messaging_events as evidence
from atlas.store.connections import PROVIDER_NAMES
from atlas.tools.connected import reachable_from
from atlas.tools.registry import (
    Account,
    JsonObject,
    ToolContext,
    register,
    schema_from_model,
    tool_error,
)


class ListMessagingEventsParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    provider: Literal["twilio", "whatsapp_business"] = Field(
        description="Required: twilio for SMS, whatsapp_business for WhatsApp."
    )
    connection: str | None = Field(
        default=None,
        min_length=1,
        max_length=200,
        description="The connected account's id; needed when several are connected.",
    )
    message_id: str | None = Field(
        default=None,
        min_length=1,
        max_length=512,
        description="Only this message's events, with its delivery status.",
    )
    direction: Literal["inbound", "outbound", "status"] | None = Field(
        default=None,
        description="Only messages received, messages sent, or delivery receipts.",
    )
    since: float | None = Field(
        default=None,
        ge=0,
        description="Only events received after this time, in Unix seconds.",
    )
    limit: int = Field(
        default=25,
        ge=1,
        le=50,
        description="How many events to return: 25 if not given, at most 50.",
    )


def messaging_events(args: JsonObject, context: ToolContext) -> str:
    """Read local verified evidence; this tool never fetches, sends or changes provider messages."""
    provider = args.get("provider")
    if provider not in {"twilio", "whatsapp_business"}:
        return tool_error("Choose Twilio or WhatsApp Business messaging evidence.")
    candidates = [
        reach
        for reach in reachable_from(context, "messaging")
        if reach.connection.provider == provider
    ]
    requested = args.get("connection")
    selected = (
        [reach for reach in candidates if reach.connection.id == requested]
        if requested
        else candidates
    )
    if len(selected) != 1:
        name = PROVIDER_NAMES[provider]
        error = (
            f"Choose an eligible {name} connection by its connection ID."
            if candidates
            else f"No {name} connection is connected now."
        )
        return tool_error(error)
    reach = selected[0]
    record_source(connection_id=reach.connection.id, provider=provider, account=reach.account)
    try:
        events = evidence.list_events(
            context.database,
            reach.connection.id,
            message_id=args.get("message_id"),
            direction=args.get("direction"),
            since=args.get("since"),
            limit=args.get("limit", 25),
        )
    except ValueError as error:
        return tool_error(str(error))
    result: JsonObject = {
        "events": events,
        "connection": reach.connection.id,
        "coverage": (
            "Verified callbacks and Atlas's accepted outbound receipts only; "
            "not complete provider history."
        ),
    }
    if message := args.get("message_id"):
        result["delivery_status"] = evidence.delivery_status(
            context.database, reach.connection.id, message
        )
    return json.dumps(result, ensure_ascii=False)


register(
    "ListMessagingEvents",
    schema_from_model(
        "Read verified incoming SMS/WhatsApp messages and saved delivery evidence. "
        "Choose a connected account; filter by message ID, direction or reception time. "
        "Delivery/read evidence does not mean the user replied. This is local callback history, "
        "not a complete provider inbox; no messages are sent or fetched. Returns the events "
        "and what they cover, with a message_id's delivery status. Not for sending a message: "
        "find that action with SearchAppActions.",
        ListMessagingEventsParams,
    ),
    messaging_events,
    needs=Account("messaging"),
    namespace="apps",
    step=("read", "your verified messaging history"),
    row=("Read messages", "reads"),
)
