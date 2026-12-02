"""Typed campaign intentions; retained plans describe work and never grant execution authority."""

import re
from dataclasses import dataclass, field
from typing import Any, Literal, cast
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from atlas import credential_values
from atlas.credential_shapes import CREDENTIAL_PATTERN
from atlas.tool_names import current_name

type CampaignMode = Literal["research", "draft", "send"]
type Requirement = Literal[
    "prospecting", "email", "verification", "research", "qualification", "draft", "sending", "crm"
]
REQUIREMENTS: tuple[Requirement, ...] = (
    "prospecting",
    "email",
    "verification",
    "research",
    "qualification",
    "draft",
    "sending",
    "crm",
)


@dataclass(frozen=True)
class SequenceStep:
    id: str
    subject: str
    body: str
    delay_days: int = 0


@dataclass(frozen=True)
class Route:
    requirements: tuple[Requirement, ...]
    connection_id: str
    tool: str
    action: str = ""
    provider: str = ""


@dataclass(frozen=True)
class SendWindow:
    days: tuple[str, ...]
    start: str
    end: str
    timezone: str
    daily_limit: int


@dataclass(frozen=True)
class Plan:
    name: str
    mode: CampaignMode
    audience: str
    desired_count: int
    exclusions: tuple[str, ...] = ()
    tone: str = ""
    cta: str = ""
    sequence: tuple[SequenceStep, ...] = ()
    routes: tuple[Route, ...] = ()
    requirements: tuple[Requirement, ...] = ()
    sender_connection_id: str = ""
    sender_accounts: tuple[str, ...] = ()
    schedule: str = ""
    timezone: str = ""
    prospect_list_id: str | None = None
    send_window: SendWindow | None = None
    crm_connection_id: str = ""
    crm_sync: bool = True


@dataclass(frozen=True)
class Progress:
    people: int = 0
    accepted: int = 0
    scheduled: int = 0
    sent: int = 0
    delivered: int = 0
    replied: int = 0
    unresolved: int = 0
    crm_pending: int = 0


@dataclass(frozen=True)
class Campaign:
    id: str
    revision: int
    status: str
    origin_task_id: str
    session_id: str
    plan: Plan
    skill_versions: dict[str, str] = field(default_factory=dict[str, str])
    progress: Progress = field(default_factory=Progress)
    blockers: tuple[str, ...] = ()
    created_at: float = 0
    updated_at: float = 0


def parse_plan(value: object) -> Plan:
    """Reject unknown or unbounded fields; draft/research plans cannot require sending."""
    data = object_fields(value, set(Plan.__dataclass_fields__))
    mode = data.get("mode")
    if mode not in {"research", "draft", "send"}:
        raise ValueError("Choose research, draft or send for this campaign.")
    required = requirements(data.get("requirements", []))
    if not required:
        required = (
            ("prospecting", "research", "qualification")
            if mode == "research"
            else REQUIREMENTS[:7]
            if mode == "send"
            else ("prospecting", "research", "qualification", "draft")
        )
    if mode != "send" and "sending" in required:
        raise ValueError("Research-only and draft-only campaigns cannot require sending.")
    sequence = tuple(_step(item) for item in objects(data.get("sequence", []), 20))
    if len({step.id for step in sequence}) != len(sequence):
        raise ValueError("Sequence step IDs must be unique.")
    return Plan(
        words(data, "name", 200, required=True),
        cast(CampaignMode, mode),
        words(data, "audience", 4000, required=True),
        integer(data, "desired_count", 1, 10000),
        strings(data.get("exclusions", []), 100, 300),
        words(data, "tone", 1000),
        words(data, "cta", 1000),
        sequence,
        tuple(_route(item) for item in objects(data.get("routes", []), 30)),
        required,
        words(data, "sender_connection_id", 200),
        strings(data.get("sender_accounts", []), 30, 320),
        words(data, "schedule", 1000),
        words(data, "timezone", 100),
        words(
            {
                "id": data.get("prospect_list_id")
                if data.get("prospect_list_id") is not None
                else ""
            },
            "id",
            200,
        )
        or None,
        _window(data.get("send_window")),
        words(data, "crm_connection_id", 200),
        _crm_sync(data.get("crm_sync", True)),
    )


def _crm_sync(value: object) -> bool:
    if type(value) is not bool:
        raise ValueError("crm_sync must be true or false.")
    return value


def requirements(value: object) -> tuple[Requirement, ...]:
    found = strings(value, 8, 30)
    if len(set(found)) != len(found) or set(found) - set(REQUIREMENTS):
        raise ValueError("Use distinct supported campaign requirements.")
    return cast(tuple[Requirement, ...], found)


def object_fields(value: object, allowed: set[str]) -> dict[str, Any]:
    if not isinstance(value, dict) or set(cast(dict[str, Any], value)) - allowed:
        raise ValueError("Use only the declared campaign fields.")
    return cast(dict[str, Any], value)


def words(data: dict[str, Any], key: str, limit: int, *, required: bool = False) -> str:
    value = data.get(key, "")
    if not isinstance(value, str) or len(value) > limit or required and not value.strip():
        raise ValueError(f"Give a bounded {'nonempty ' if required else ''}text value for {key}.")
    # Real secrets only: redact also rewrites ordinary copy ("the secret: teams that win").
    if credential_values.contains(value) or CREDENTIAL_PATTERN.search(value):
        raise ValueError("Keep secrets out of campaign plans.")
    return value.strip()


def integer(data: dict[str, Any], key: str, minimum: int, maximum: int) -> int:
    value = data.get(key)
    if type(value) is not int or not minimum <= value <= maximum:
        raise ValueError(f"Give {key} as an integer from {minimum} to {maximum}.")
    return value


def strings(value: object, limit: int, width: int) -> tuple[str, ...]:
    if not isinstance(value, list) or len(cast(list[object], value)) > limit:
        raise ValueError("Give a bounded list of text values.")
    return tuple(
        words({"value": item}, "value", width, required=True) for item in cast(list[object], value)
    )


def objects(value: object, limit: int) -> list[dict[str, Any]]:
    if not isinstance(value, list) or len(cast(list[object], value)) > limit:
        raise ValueError("Give a bounded list of records.")
    records = cast(list[object], value)
    if any(not isinstance(item, dict) for item in records):
        raise ValueError("Every campaign record must be an object.")
    return [cast(dict[str, Any], item) for item in records]


def _step(value: dict[str, Any]) -> SequenceStep:
    data = object_fields(value, set(SequenceStep.__dataclass_fields__))
    return SequenceStep(
        words(data, "id", 64, required=True),
        words(data, "subject", 1000),
        words(data, "body", 20000),
        integer({"delay_days": data.get("delay_days", 0)}, "delay_days", 0, 365),
    )


def _route(value: dict[str, Any]) -> Route:
    data = object_fields(value, set(Route.__dataclass_fields__))
    needs = requirements(data.get("requirements", []))
    if not needs:
        raise ValueError("A selected operation must name its required outputs.")
    return Route(
        needs,
        words(data, "connection_id", 200, required=True),
        # A plan saved before its tool was renamed names it as it is now (`atlas.tool_names`).
        current_name(words(data, "tool", 100, required=True)),
        words(data, "action", 200),
        words(data, "provider", 100),
    )


def _window(value: object) -> SendWindow | None:
    if value is None:
        return None
    data = object_fields(value, set(SendWindow.__dataclass_fields__))
    days = strings(data.get("days"), 7, 3)
    if (
        not days
        or len(set(days)) != len(days)
        or set(days) - {"mon", "tue", "wed", "thu", "fri", "sat", "sun"}
    ):
        raise ValueError("Choose distinct sending weekdays.")
    start, end = words(data, "start", 5, required=True), words(data, "end", 5, required=True)
    if (
        not re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", start)
        or not re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", end)
        or start >= end
    ):
        raise ValueError("Choose a same-day sending window as HH:MM, start before end.")
    zone = words(data, "timezone", 100, required=True)
    try:
        ZoneInfo(zone)
    except (ZoneInfoNotFoundError, ValueError) as error:
        raise ValueError("Choose a valid named sending timezone.") from error
    return SendWindow(days, start, end, zone, integer(data, "daily_limit", 1, 10000))
