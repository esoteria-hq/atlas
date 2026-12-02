"""Campaign plan tool schemas describe bounded intentions without a second provider catalog."""

from copy import deepcopy

from atlas.campaign_types import REQUIREMENTS
from atlas.tools.registry import JsonObject


def plan_schema(*, changes: bool = False) -> JsonObject:
    text = {"type": "string"}
    strings = {"type": "array", "items": text, "maxItems": 100}
    needs = {
        "type": "array",
        "items": {"type": "string", "enum": list(REQUIREMENTS)},
        "maxItems": 8,
        "uniqueItems": True,
    }
    schema: JsonObject = {
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "crm_connection_id": {**text, "maxLength": 200},
            "crm_sync": {"type": "boolean"},
            "name": {**text, "minLength": 1, "maxLength": 200},
            "mode": {**text, "enum": ["research", "draft", "send"]},
            "audience": {**text, "minLength": 1, "maxLength": 4000},
            "desired_count": {"type": "integer", "minimum": 1, "maximum": 10000},
            "exclusions": strings,
            "tone": {**text, "maxLength": 1000},
            "cta": {**text, "maxLength": 1000},
            "requirements": needs,
            "prospect_list_id": {"type": ["string", "null"]},
            "sender_connection_id": text,
            "sender_accounts": strings,
            "schedule": {
                **text,
                "description": "now or an ISO timestamp with timezone; "
                "unresolved wording cannot send.",
            },
            "timezone": text,
            "send_window": {
                "type": ["object", "null"],
                "additionalProperties": False,
                "properties": {
                    "days": {
                        "type": "array",
                        "items": {
                            "type": "string",
                            "enum": ["mon", "tue", "wed", "thu", "fri", "sat", "sun"],
                        },
                    },
                    "start": text,
                    "end": text,
                    "timezone": text,
                    "daily_limit": {"type": "integer", "minimum": 1, "maximum": 10000},
                },
                "required": ["days", "start", "end", "timezone", "daily_limit"],
            },
            "sequence": {
                "type": "array",
                "maxItems": 20,
                "items": {
                    "type": "object",
                    "additionalProperties": False,
                    "properties": {
                        "id": {**text, "maxLength": 64},
                        "subject": {**text, "maxLength": 1000},
                        "body": {**text, "maxLength": 20000},
                        "delay_days": {"type": "integer", "minimum": 0, "maximum": 365},
                    },
                    "required": ["id", "subject", "body"],
                },
            },
            "routes": {
                "type": "array",
                "maxItems": 30,
                "items": {
                    "type": "object",
                    "additionalProperties": False,
                    "properties": {
                        "requirements": needs,
                        "connection_id": text,
                        "tool": text,
                        "action": text,
                        "provider": text,
                    },
                    "required": ["requirements", "connection_id", "tool"],
                },
            },
        },
        "required": [] if changes else ["name", "mode", "audience", "desired_count"],
    }
    return deepcopy(schema)
