"""Verified Google notices durably wake independent source readers without model work on ingress."""

import base64
import binascii
import hmac
import logging
import sqlite3
from collections.abc import Callable
from datetime import datetime

import httpx
from fastapi import FastAPI, Request
from pydantic import ValidationError
from starlette.responses import JSONResponse

from atlas.api import callback_body
from atlas.api.contracts.google_events import (
    GmailNotice,
    GoogleEventReceipt,
    GoogleEventUnchecked,
    PubSubEnvelope,
)
from atlas.api.notice_refusals import refuser
from atlas.integrations import google_channel_bindings, google_event_bindings, google_push_auth
from atlas.integrations.providers import products
from atlas.source_event_route import MOST_BYTES
from atlas.store import connections, google_callbacks, jobs, notices, offers

logger = logging.getLogger(__name__)

PRODUCT_NAMES = {
    "gmail": "Gmail",
    "calendar": "Calendar",
    "drive": "Drive",
    "chat": "Chat",
    "meet": "Meet",
}


def add_routes(
    app: FastAPI,
    database: sqlite3.Connection,
    clock: Callable[[], datetime],
    certificates_http: httpx.AsyncClient | None = None,
) -> None:
    certificates = google_push_auth.Certificates(certificates_http)

    @app.post("/events/google/{route}", response_model=GoogleEventReceipt)
    async def receive(route: str, request: Request) -> GoogleEventReceipt | JSONResponse:
        binding = google_event_bindings.load(route)

        refused = refuser(database, "google", route, clock)

        if binding is None:
            return refused("unknown binding", 404, "Unknown event binding.")
        account = connections.find_connection(database, binding.connection_id)
        if (
            account is None
            or account.provider != "google"
            or account.state != "connected"
            or (PRODUCT_NAMES[binding.product] not in products(account.provider, account.scopes))
        ):
            return refused(
                "the account or its permission was removed",
                403,
                "The account or resource grant was removed.",
            )
        if binding.product == "gmail":
            verdict = await _identity(certificates, request, binding, now=clock().timestamp())
            if isinstance(verdict, google_push_auth.Unchecked):
                return _deliver_again(route, verdict.cause)
            if isinstance(verdict, google_push_auth.Invalid):
                return refused("bad Pub/Sub identity", 401, "Invalid Pub/Sub identity.")
            raw = await callback_body.read(request, MOST_BYTES)
            if raw is None:
                return refused("too large", 413, "Event body too large.")
            try:
                envelope = PubSubEnvelope.model_validate_json(raw)
                notice = GmailNotice.model_validate_json(
                    base64.b64decode(envelope.message.data, validate=True)
                )
            except (ValidationError, ValueError, binascii.Error):
                return refused("unreadable Gmail notice", 400, "Invalid Gmail notice.")
            if (
                notice.emailAddress.lower() != account.address
                or notice.emailAddress.lower() not in binding.resources
            ):
                return refused("another mailbox", 403, "Wrong mailbox.")
            delivery, product = envelope.message.messageId, "mail"
        else:
            channel = google_channel_bindings.load(request.headers.get("x-goog-channel-id", ""))
            if (
                channel is None
                or channel.route != route
                or channel.connection_id != binding.connection_id
                or channel.binding_revision != binding.revision
                or channel.expires_at <= clock().timestamp()
                or (
                    channel.resource not in binding.resources
                    or channel.resource_id != request.headers.get("x-goog-resource-id")
                    or not hmac.compare_digest(
                        channel.token, request.headers.get("x-goog-channel-token", "")
                    )
                )
            ):
                return refused(
                    "an unknown, expired or replaced channel", 401, "Invalid resource channel."
                )
            number = request.headers.get("x-goog-message-number", "")
            # Any state of an authentic channel wakes a fresh read: Google's docs name more
            # states than their tables list (Drive's example sends "changed").
            if not number.isdigit() or not request.headers.get("x-goog-resource-state"):
                return refused("unreadable notification", 400, "Invalid resource notification.")
            delivery, product = (
                channel.id + ":" + number,
                "google:" + route + ":" + channel.resource,
            )
        if (
            google_event_bindings.load(route) != binding
            or connections.find_connection(database, account.id) != account
        ):
            return refused(
                "the binding changed while it was checked",
                403,
                "The binding changed during verification.",
            )
        now = clock().timestamp()
        duplicate = google_callbacks.receive(database, route, delivery, product, account.id, now)
        notices.taken(database, "gmail" if product == "mail" else binding.product, now=now)
        if product == "mail" and not duplicate:
            # New mail may answer offered times: the offers job reads it now, not in 15 minutes.
            jobs.set_due_now(database, offers.JOB, now=now)
        return JSONResponse(
            GoogleEventReceipt(accepted=True, duplicate=duplicate).model_dump(),
            status_code=202,
        )


async def _identity(
    certificates: google_push_auth.Certificates,
    request: Request,
    binding: google_event_bindings.Binding,
    *,
    now: float,
) -> google_push_auth.Verdict:
    """Whether the push's bearer token is the Pub/Sub sender's the binding names."""
    bearer = request.headers.get("authorization", "").removeprefix("Bearer ")
    return await certificates.check(
        bearer, binding.callback_url or "", binding.service_account or "", now=now
    )


def _deliver_again(route: str, cause: str) -> JSONResponse:
    """A Gmail notice Atlas couldn't check: Atlas's own failure, never the sender's, so no
    Rejected notice; any answer but a 2xx has Pub/Sub deliver it again later."""
    logger.warning("google notice on route %s left for Pub/Sub to deliver again: %s", route, cause)
    return JSONResponse(
        GoogleEventUnchecked(
            error="Couldn't check the Pub/Sub identity; deliver it again."
        ).model_dump(),
        status_code=503,
    )
