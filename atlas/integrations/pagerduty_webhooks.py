"""Sealed PagerDuty Webhooks v3 bindings, multi-secret HMAC verification, and event parsing."""

import hashlib
import hmac
import json
import re
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Any, Literal, cast
from urllib.parse import urlsplit

from atlas import paths
from atlas.integrations.tokens import read_private, write_private
from atlas.source_event_route import ROUTE

MIN_SECRET_LENGTH = 32
MAX_SECRETS = 4
_HEX_SHA256 = re.compile(r"[0-9a-fA-F]{64}")
_MAX_SIGNATURE_HEADER = 4096
_MAX_SIGNATURE_ENTRIES = 16

type IncidentStatus = Literal["triggered", "acknowledged", "resolved", "unknown"]

SUPPORTED_EVENTS = frozenset(
    {
        "incident.triggered",
        "incident.escalated",
        "incident.acknowledged",
        "incident.resolved",
        "incident.reassigned",
        "incident.priority_updated",
    }
)


@dataclass(frozen=True)
class Binding:
    routine_id: str
    generation: int
    secrets: tuple[str, ...]
    # The generation the user last switched the workflow on with; until then a delivery is a test.
    armed: int = 0


@dataclass(frozen=True)
class PagerDutyIncidentEvent:
    event_id: str
    event_type: str
    occurred_at: str
    incident_id: str
    incident_number: int | None
    title: str
    status: IncidentStatus
    urgency: str
    service_name: str
    html_url: str


def save(route: str, binding: Binding) -> None:
    if not ROUTE.fullmatch(route) or not binding.routine_id or binding.generation < 1:
        raise ValueError("Choose a protected PagerDuty route and current workflow.")
    if not 1 <= len(binding.secrets) <= MAX_SECRETS or any(
        len(secret) < MIN_SECRET_LENGTH for secret in binding.secrets
    ):
        raise ValueError("Provide 1 to 4 signing secrets of at least 32 characters each.")
    write_private(_path(route), asdict(binding))


def load(route: str) -> Binding | None:
    if not ROUTE.fullmatch(route):
        return None
    try:
        raw = cast(dict[str, Any], read_private(_path(route)))
        return _parse_binding(raw)
    except (OSError, ValueError, TypeError, KeyError):
        return None


def _parse_binding(raw: dict[str, Any]) -> Binding | None:
    routine_id = raw["routine_id"]
    generation = raw["generation"]
    raw_secrets = raw["secrets"]
    armed = raw.get("armed", 0)
    valid_meta = (
        isinstance(routine_id, str)
        and bool(routine_id)
        and type(generation) is int
        and generation >= 1
        and type(armed) is int
    )
    if not valid_meta or not isinstance(raw_secrets, list):
        return None
    secrets_list = cast(list[object], raw_secrets)
    if not 1 <= len(secrets_list) <= MAX_SECRETS or not all(
        isinstance(s, str) and len(s) >= MIN_SECRET_LENGTH for s in secrets_list
    ):
        return None
    return Binding(routine_id, generation, tuple(cast(list[str], secrets_list)), armed)


def all_bindings() -> list[tuple[str, Binding]]:
    result: list[tuple[str, Binding]] = []
    for file in paths.credentials_dir().glob("pagerduty-event-*.json"):
        route = file.stem.removeprefix("pagerduty-event-")
        binding = load(route)
        if binding:
            result.append((route, binding))
    return result


def for_routine(routine_id: str) -> list[tuple[str, Binding]]:
    return [
        (route, binding) for route, binding in all_bindings() if binding.routine_id == routine_id
    ]


def arm(routine_id: str) -> None:
    """The workflow is on: a later pause holds this generation's deliveries for resume."""
    for route, binding in for_routine(routine_id):
        if binding.armed != binding.generation:
            save(route, replace(binding, armed=binding.generation))


def remove_routine(routine_id: str) -> None:
    for route, _binding in for_routine(routine_id):
        _path(route).unlink(missing_ok=True)


def verify_signature(secrets: tuple[str, ...], signature_header: str, raw_body: bytes) -> bool:
    """Verify PagerDuty v3 X-PagerDuty-Signature (`v1=<hex>` comma-separated list)."""
    if not secrets or not signature_header or len(signature_header) > _MAX_SIGNATURE_HEADER:
        return False
    candidates: list[str] = []
    for entry in signature_header.split(",")[:_MAX_SIGNATURE_ENTRIES]:
        version, sep, digest = entry.strip().partition("=")
        if sep and version.lower() == "v1" and _HEX_SHA256.fullmatch(digest):
            candidates.append(digest.lower())
    if not candidates:
        return False
    matched = False
    for secret in secrets:
        expected = hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
        for candidate in candidates:
            if hmac.compare_digest(expected, candidate):
                matched = True
    return matched


def parse_event(raw_body: bytes) -> PagerDutyIncidentEvent | None:
    """Parse a PagerDuty Webhooks v3 envelope into bounded summary fields.

    Returns None for valid envelopes whose event_type is outside SUPPORTED_EVENTS.
    Raises ValueError for malformed JSON or missing required incident identity fields.
    """
    try:
        decoded = raw_body.decode("utf-8")
        payload: object = json.loads(decoded, parse_constant=_forbid_nonfinite)
    except (UnicodeDecodeError, ValueError) as error:
        raise ValueError("Invalid PagerDuty JSON payload.") from error
    if not isinstance(payload, dict):
        raise ValueError("PagerDuty payload must be a JSON object.")
    event = cast(dict[str, Any], payload).get("event")
    if not isinstance(event, dict):
        raise ValueError("PagerDuty payload is missing an event object.")
    event_obj = cast(dict[str, Any], event)

    event_id = _required_id(event_obj.get("id"), "event.id")
    event_type = _required_id(event_obj.get("event_type"), "event.event_type")
    if event_type not in SUPPORTED_EVENTS:
        return None

    data = event_obj.get("data")
    if not isinstance(data, dict):
        raise ValueError("PagerDuty incident event is missing a data object.")
    data_obj = cast(dict[str, Any], data)
    incident_id = _required_id(data_obj.get("id"), "event.data.id")

    raw_number = data_obj.get("number")
    incident_number = raw_number if type(raw_number) is int else None
    service = data_obj.get("service")
    service_name = ""
    if isinstance(service, dict):
        service_obj = cast(dict[str, Any], service)
        service_name = _bounded_str(service_obj.get("summary") or service_obj.get("name"), 200)

    return PagerDutyIncidentEvent(
        event_id=event_id,
        event_type=event_type,
        occurred_at=_bounded_str(event_obj.get("occurred_at"), 64),
        incident_id=incident_id,
        incident_number=incident_number,
        title=_bounded_str(data_obj.get("title"), 500),
        status=_incident_status(data_obj.get("status")),
        urgency=_bounded_str(data_obj.get("urgency"), 32),
        service_name=service_name,
        html_url=_safe_https_url(data_obj.get("html_url")),
    )


def _incident_status(value: object) -> IncidentStatus:
    if value == "triggered":
        return "triggered"
    if value == "acknowledged":
        return "acknowledged"
    if value == "resolved":
        return "resolved"
    return "unknown"


def _forbid_nonfinite(constant: str) -> object:
    raise ValueError(f"Non-finite JSON constant: {constant}")


def _required_id(value: object, name: str) -> str:
    if not isinstance(value, str):
        raise ValueError(f"Missing required field {name}.")
    stripped = value.strip()
    if not stripped or len(stripped) > 128:
        raise ValueError(f"Invalid required field {name}.")
    return stripped


def _bounded_str(value: object, limit: int) -> str:
    if not isinstance(value, str):
        return ""
    return value.strip()[:limit]


def _safe_https_url(value: object) -> str:
    if not isinstance(value, str):
        return ""
    candidate = value.strip()[:512]
    parts = urlsplit(candidate)
    if parts.scheme != "https" or not parts.netloc:
        return ""
    return candidate


def _path(route: str) -> Path:
    return paths.credentials_dir() / ("pagerduty-event-" + route + ".json")
