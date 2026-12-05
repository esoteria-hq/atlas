"""Keep messaging window evidence, Left out and accepted send receipts at the selected-account
boundary."""

import sqlite3
from typing import Any

from atlas.connections.reach import Reach
from atlas.integrations.errors import ProviderError
from atlas.store import messaging_events
from atlas.store.left_out import left_out_among, refusal
from atlas.tools.registry import ToolContext

# Each messaging send, by its provider and action, and the argument naming who it goes to.
_RECIPIENT = {
    ("twilio", "send_message"): "To",
    ("whatsapp_business", "send_text"): "to",
    ("whatsapp_business", "send_template"): "to",
}


def check_recipient(
    context: ToolContext, reach: Reach, action: str, arguments: dict[str, Any]
) -> None:
    """Recheck who a message goes to before proposing and executing it: nobody Left out on their
    Rolodex page, by their number however it is written (or, for WhatsApp, their WhatsApp handle),
    and for WhatsApp text signed inbound evidence. Raises ProviderError."""
    provider = reach.connection.provider
    if (field := _RECIPIENT.get((provider, action))) is None:
        return
    number = str(arguments.get(field, ""))
    handles = [number, f"whatsapp:{number}"] if provider == "whatsapp_business" else [number]
    if held := left_out_among(handles):
        raise ProviderError("not_allowed", refusal(*held[0]))
    if provider != "whatsapp_business" or action != "send_text":
        return
    moment = messaging_events.last_inbound(
        context.database, reach.connection.id, from_address=number
    )
    now = context.clock().timestamp()
    if moment is None or not 0 <= now - moment < 86400:
        raise ProviderError(
            "not_allowed",
            "This recipient has no verified inbound WhatsApp message within 24 hours. "
            "Use an approved template or wait for their reply.",
        )


def accepted(
    context: ToolContext,
    reach: Reach,
    action: str,
    arguments: dict[str, Any],
    answer: dict[str, Any],
) -> None:
    """Persist the provider's accepted message ID; never claim delivery from a send response."""
    provider = reach.connection.provider
    if (provider, action) not in _RECIPIENT:
        return
    now = context.clock().timestamp()
    if provider == "twilio":
        message_id = answer["sid"]
        sender, recipient = reach.connection.settings["from_number"], arguments["To"]
        body = arguments["Body"]
        state = answer.get("status") or "accepted"
    else:
        message_id = answer["messages"][0]["id"]
        sender, recipient = reach.connection.settings["phone"], arguments["to"]
        body = arguments.get("text", {}).get("body", "")
        state = "accepted"
    try:
        messaging_events.record(
            context.database,
            reach.connection.id,
            {
                "provider": provider,
                "message_id": message_id,
                "direction": "outbound",
                "status": state,
                "from": sender,
                "to": recipient,
                "body": body,
                "account_sid": reach.connection.settings.get("account_sid", ""),
                "provider_time": now,
                "received_at": now,
            },
        )
    except (sqlite3.Error, ValueError) as error:
        raise ProviderError(
            "failed",
            f"The provider accepted message {message_id}, but its local receipt could not "
            "be saved. Check it before retrying.",
            uncertain=True,
        ) from error
