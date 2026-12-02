"""Provider acceptance receipts for reviewed Twilio and WhatsApp message sends."""

from dataclasses import dataclass
from typing import cast

from atlas.store.approvals import Card, JsonObject


@dataclass(frozen=True)
class AcceptedMessage:
    provider: str
    receipt_id: str


def of_action(card: Card, result: JsonObject) -> AcceptedMessage | None:
    """Read only the matching stored messaging send's validated response, never infer delivery."""
    if card.payload.get("tool") != "RunAppAction":
        return None
    call = card.payload.get("arguments")
    answer = result.get("response")
    if not isinstance(call, dict) or not isinstance(answer, dict):
        return None
    call, answer = cast(JsonObject, call), cast(JsonObject, answer)
    source = card.payload.get("context")
    bound = (
        cast(JsonObject, source).get("provider") if isinstance(source, dict) else call.get("app")
    )
    action = call.get("action")
    if not isinstance(action, str) or not action.startswith("send_"):
        return None
    if bound == "twilio":
        receipt = answer.get("sid")
        provider = "Twilio"
    elif bound == "whatsapp_business":
        messages = answer.get("messages")
        receipt = (
            cast(JsonObject, messages[0]).get("id")
            if isinstance(messages, list) and messages and isinstance(messages[0], dict)
            else None
        )
        provider = "WhatsApp Business"
    else:
        return None
    return AcceptedMessage(provider, receipt) if isinstance(receipt, str) and receipt else None
