"""Signed PagerDuty Webhooks v3 callbacks retain bounded incident evidence under routines."""

import json
import sqlite3
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import datetime
from typing import cast

from fastapi import FastAPI, Request
from starlette.responses import JSONResponse

from atlas.api import callback_body
from atlas.api.notice_refusals import Refuser, refuser
from atlas.integrations import pagerduty_webhooks
from atlas.store import custom_webhook_receipts, notices, observations, passed_over, routines
from atlas.store.db import transaction
from atlas.tools.untrusted import carries_a_secret

MOST_BYTES = 32768
_OBSERVATION_SOURCE = cast(observations.ObservationSource, "pagerduty.incident")


@dataclass(frozen=True)
class _VerifiedDelivery:
    route: str
    binding: pagerduty_webhooks.Binding
    routine: routines.Routine
    event: pagerduty_webhooks.PagerDutyIncidentEvent
    event_data: dict[str, object]


def add_routes(app: FastAPI, database: sqlite3.Connection, clock: Callable[[], datetime]) -> None:
    @app.post("/events/pagerduty/{route}")
    async def receive(route: str, request: Request) -> JSONResponse:
        return await _handle_delivery(database, clock, route, request)


async def _handle_delivery(
    database: sqlite3.Connection,
    clock: Callable[[], datetime],
    route: str,
    request: Request,
) -> JSONResponse:
    binding = pagerduty_webhooks.load(route)
    routine = routines.find(database, binding.routine_id) if binding else None
    refused = refuser(database, "webhook", route, clock)

    if binding is None or routine is None or routine.deleted:
        return refused(
            "unknown pagerduty webhook, or its routine was deleted",
            404,
            "Unknown webhook.",
        )
    verified = await _verify_and_parse(request, binding, refused)
    if isinstance(verified, JSONResponse):
        return verified
    event, event_data = verified
    if pagerduty_webhooks.load(route) != binding or routines.find(database, routine.id) != routine:
        return refused(
            "the webhook changed while it was checked",
            403,
            "The webhook changed during verification.",
        )
    delivery = _VerifiedDelivery(route, binding, routine, event, event_data)
    inserted = _record_delivery(database, delivery, clock().timestamp())
    return JSONResponse({"accepted": True, "duplicate": not inserted}, status_code=202)


async def _verify_and_parse(
    request: Request,
    binding: pagerduty_webhooks.Binding,
    refused: Refuser,
) -> tuple[pagerduty_webhooks.PagerDutyIncidentEvent, dict[str, object]] | JSONResponse:
    raw = await callback_body.read(request, MOST_BYTES)
    if raw is None:
        return refused("too large", 413, "Event body too large.")
    signature = request.headers.get("x-pagerduty-signature", "")
    if not pagerduty_webhooks.verify_signature(binding.secrets, signature, raw):
        return refused("bad signature", 401, "Invalid signature.")
    try:
        event = pagerduty_webhooks.parse_event(raw)
    except ValueError:
        return refused("not the pagerduty event shape", 400, "Invalid PagerDuty event schema.")
    if event is None:
        return JSONResponse({"accepted": False, "ignored": True}, status_code=200)
    event_data = asdict(event)
    if carries_a_secret(raw.decode("utf-8", errors="replace")) or carries_a_secret(
        json.dumps(event_data)
    ):
        return refused(
            "payload carries what looks like a secret",
            400,
            "Event payload must not carry secrets.",
        )
    return event, event_data


def _record_delivery(
    database: sqlite3.Connection,
    delivery: _VerifiedDelivery,
    now: float,
) -> bool:
    route, binding, routine = delivery.route, delivery.binding, delivery.routine
    event = delivery.event
    with transaction(database):
        notices.taken(database, "webhook", now=now)
        inserted = custom_webhook_receipts.record(
            database, route, binding.generation, event.event_id, now
        )
        if not inserted:
            return False
        if not (routine.enabled or binding.armed == binding.generation):
            passed_over.record(
                database,
                [
                    passed_over.PassedOver(
                        None,
                        "pagerduty",
                        "pagerduty.incident",
                        event.event_id,
                        now,
                        "disarmed",
                        container=route,
                        title=f"{routine.name}: {event.event_type}",
                    )
                ],
                now=now,
            )
            return True
        observations.receive(
            database,
            observations.Observation(
                _OBSERVATION_SOURCE,
                "",
                event.incident_id,
                f"{route}:{binding.generation}:{event.event_id}",
                now,
                {
                    "provider": "pagerduty",
                    "route": route,
                    "binding_revision": binding.generation,
                    "routine_id": routine.id,
                    "event_kind": event.event_type,
                    "event": delivery.event_data,
                    "complete_history": False,
                },
            ),
            now,
        )
        return True


def current(database: sqlite3.Connection, observation: observations.Observation) -> bool:
    admission = observations.admission_of(observation)
    binding = pagerduty_webhooks.load(admission.route) if admission.route is not None else None
    return bool(
        binding
        and binding.routine_id == observation.context.get("routine_id")
        and binding.generation == admission.binding_revision
    )
