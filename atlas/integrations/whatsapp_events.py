"""Authenticate raw Meta callbacks and decode only the selected business phone's evidence."""

import hashlib
import hmac
import json
import math
import re
from collections.abc import Mapping
from typing import Any, cast


def verify_signature(
    rawbody: bytes, headers: Mapping[str, str], secrets: Mapping[str, str]
) -> bool:
    """Check the raw request before any JSON parsing; credentials never enter event data."""
    secret = secrets.get("app_secret", "")
    signature = next(
        (value for name, value in headers.items() if name.lower() == "x-hub-signature-256"), ""
    )
    if not secret or len(rawbody) > 262144:
        return False
    expected = "sha256=" + hmac.new(secret.encode(), rawbody, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected.encode(), signature.encode())


def _object(value: object) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError("Unsupported Meta callback object")
    return cast(dict[str, Any], value)


def _list(value: object) -> list[dict[str, Any]]:
    if not isinstance(value, list) or len(cast(list[object], value)) > 100:
        raise ValueError("Unsupported Meta callback list")
    return [_object(row) for row in cast(list[object], value)]


def _time(value: object) -> float:
    if not isinstance(value, str) or not value.isdigit():
        raise ValueError("Missing Meta event timestamp")
    moment = float(value)
    if not math.isfinite(moment) or moment <= 0:
        raise ValueError("Invalid Meta event timestamp")
    return moment


def events(rawbody: bytes, settings: Mapping[str, str]) -> list[dict[str, Any]]:
    """Refuse wrong-account batches atomically; retain bounded text or media metadata."""
    try:
        decoded: object = json.loads(rawbody)
    except (UnicodeError, RecursionError) as error:
        raise ValueError("Invalid WhatsApp event JSON") from error
    raw = _object(decoded)
    if raw.get("object") != "whatsapp_business_account":
        raise ValueError("Not a WhatsApp business event")
    result: list[dict[str, Any]] = []
    for entry in _list(raw.get("entry")):
        if entry.get("id") != settings.get("waba"):
            raise ValueError("Wrong WhatsApp business account")
        for change in _list(entry.get("changes")):
            if change.get("field") != "messages":
                continue
            value = _object(change.get("value"))
            if value.get("messaging_product") != "whatsapp" or _object(value.get("metadata")).get(
                "phone_number_id"
            ) != settings.get("phone"):
                raise ValueError("Wrong WhatsApp phone")
            for message in _list(value.get("messages", [])):
                sender = message.get("from", "")
                if not isinstance(sender, str) or not re.fullmatch(r"[1-9][0-9]{6,14}", sender):
                    raise ValueError("Invalid WhatsApp sender")
                body = (
                    _object(message.get("text")).get("body", "")
                    if message.get("type") == "text"
                    else ""
                )
                if not isinstance(body, str) or len(body) > 65536:
                    raise ValueError("Invalid WhatsApp text")
                result.append(
                    _event(
                        message,
                        {
                            "direction": "inbound",
                            "status": "received",
                            "from": sender,
                            "to": settings["phone"],
                            "body": body,
                            "num_media": int(message.get("type") != "text"),
                        },
                    )
                )
            for status in _list(value.get("statuses", [])):
                state, recipient = status.get("status"), status.get("recipient_id", "")
                if (
                    state not in {"sent", "delivered", "read", "failed", "deleted"}
                    or not isinstance(recipient, str)
                    or not re.fullmatch(r"[1-9][0-9]{6,14}", recipient)
                ):
                    raise ValueError("Invalid WhatsApp status")
                result.append(
                    _event(
                        status,
                        {
                            "direction": "status",
                            "status": state,
                            "from": settings["phone"],
                            "to": recipient,
                            "error": json.dumps(status.get("errors", []))[:1000],
                        },
                    )
                )
    if len(result) > 100:
        raise ValueError("Too many callback events")
    return result


def _event(raw: dict[str, Any], fields: dict[str, Any]) -> dict[str, Any]:
    identity = raw.get("id")
    if not isinstance(identity, str) or not identity or len(identity) > 512:
        raise ValueError("Missing WhatsApp message ID")
    return {
        "provider": "whatsapp_business",
        "message_id": identity,
        "provider_time": _time(raw.get("timestamp")),
        **fields,
    }
