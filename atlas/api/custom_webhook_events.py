"""Fresh signed callbacks retain declared evidence under the current workflow."""

import hashlib
import hmac
import sqlite3
from collections.abc import Callable
from datetime import datetime

from fastapi import FastAPI, Request
from pydantic import ValidationError
from starlette.responses import JSONResponse

from atlas.api import callback_body
from atlas.api.contracts.webhooks import WebhookDelivery, WebhookReceipt
from atlas.api.notice_refusals import refuser
from atlas.integrations import custom_webhooks
from atlas.store import custom_webhook_receipts, notices, observations, passed_over, routines
from atlas.store.db import transaction
from atlas.tools.untrusted import carries_a_secret

MOST_BYTES = 8192


def valid_data(binding: custom_webhooks.Binding, delivery: WebhookDelivery) -> bool:
    fields = {field["name"]: field for field in binding.fields}
    if set(delivery.data) - fields.keys():
        return False
    for name, field in fields.items():
        if name not in delivery.data:
            if field["required"]:
                return False
            continue
        value = delivery.data[name]
        kind = field["kind"]
        if kind == "string" and (not isinstance(value, str) or len(value) > 2048):
            return False
        if kind == "boolean" and type(value) is not bool:
            return False
        if kind == "number" and type(value) not in {int, float}:
            return False
    return not carries_a_secret(delivery.model_dump_json())


def add_routes(app: FastAPI, database: sqlite3.Connection, clock: Callable[[], datetime]) -> None:
    @app.post("/events/custom/{route}", response_model=WebhookReceipt)
    async def receive(route: str, request: Request) -> WebhookReceipt | JSONResponse:
        binding = custom_webhooks.load(route)
        routine = routines.find(database, binding.routine_id) if binding else None

        refused = refuser(database, "webhook", route, clock)

        if binding is None or routine is None or routine.deleted:
            return refused("unknown webhook, or its routine was deleted", 404, "Unknown webhook.")
        raw = await callback_body.read(request, MOST_BYTES)
        if raw is None:
            return refused("too large", 413, "Event body too large.")
        stamp = request.headers.get("x-atlas-event-time", "")
        expected = (
            "v1="
            + hmac.new(
                binding.secret.encode(), stamp.encode() + b":" + raw, hashlib.sha256
            ).hexdigest()
        )
        if (
            len(stamp) > 16
            # isdigit alone passes "²", which int() can't read.
            or not (stamp.isascii() and stamp.isdigit())
            or abs(clock().timestamp() - int(stamp)) > 300
            or not hmac.compare_digest(expected, request.headers.get("x-atlas-event-signature", ""))
        ):
            return refused("bad or stale signature", 401, "Invalid or stale signature.")
        try:
            delivery = WebhookDelivery.model_validate_json(raw)
        except ValidationError:
            return refused("not the event shape", 400, "Invalid event schema.")
        if not valid_data(binding, delivery):
            return refused(
                "fields not the declared ones, or one looks like a secret",
                400,
                "Event fields do not match the declared schema.",
            )
        if custom_webhooks.load(route) != binding or routines.find(database, routine.id) != routine:
            return refused(
                "the webhook changed while it was checked",
                403,
                "The webhook changed during verification.",
            )
        now = clock().timestamp()
        notices.taken(database, "webhook", now=now)
        with transaction(database):
            inserted = custom_webhook_receipts.record(
                database, route, binding.generation, delivery.delivery_id, now
            )
            # Paused after being switched on, the owning routine holds the event until resume.
            if inserted and not (routine.enabled or binding.armed == binding.generation):
                passed_over.record(
                    database,
                    [
                        passed_over.PassedOver(
                            None,
                            "webhook",
                            "webhook",
                            delivery.delivery_id,
                            now,
                            "disarmed",
                            container=route,
                            title=f"{routine.name}: {delivery.event_kind}",
                        )
                    ],
                    now=now,
                )
            if inserted and (routine.enabled or binding.armed == binding.generation):
                observations.receive(
                    database,
                    observations.Observation(
                        "custom.webhook",
                        "",
                        delivery.resource,
                        route + ":" + str(binding.generation) + ":" + delivery.delivery_id,
                        now,
                        {
                            "route": route,
                            "binding_revision": binding.generation,
                            "routine_id": routine.id,
                            "event_kind": delivery.event_kind,
                            "signed_delivery": delivery.model_dump(),
                            "complete_history": False,
                        },
                    ),
                    now,
                )
        return JSONResponse(
            WebhookReceipt(accepted=True, duplicate=not bool(inserted)).model_dump(),
            status_code=202,
        )


def current(database: sqlite3.Connection, observation: observations.Observation) -> bool:
    admission = observations.admission_of(observation)
    binding = custom_webhooks.load(admission.route) if admission.route is not None else None
    return bool(
        binding
        and binding.routine_id == observation.context.get("routine_id")
        and binding.generation == admission.binding_revision
    )
