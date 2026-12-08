"""Authenticate messaging callbacks before atomically storing current-account evidence."""

import hmac
import sqlite3
from collections.abc import Callable
from datetime import datetime
from typing import Any

from fastapi import FastAPI, Request
from pydantic import ValidationError
from starlette.responses import JSONResponse, PlainTextResponse, Response

from atlas.api import callback_body
from atlas.api.contracts.messaging_callbacks import (
    MessagingCallbackEvent,
    MessagingCallbackReceipt,
    MetaChallenge,
)
from atlas.api.notice_refusals import refuser
from atlas.apps import switched_off
from atlas.integrations import messaging_bindings, twilio_messaging, whatsapp_events
from atlas.integrations.tokens import load_key_secrets
from atlas.store import messaging_events, notices
from atlas.store.connections import Connection, find_connection
from atlas.store.db import transaction

MOST_BYTES = 256 * 1024


def add_routes(app: FastAPI, database: sqlite3.Connection, clock: Callable[[], datetime]) -> None:
    """Add independently authenticated provider routes; callback receipt never starts a send."""

    @app.post(
        "/events/twilio/{route}",
        response_class=Response,
        responses={200: {"content": {"application/xml": {}}, "description": "TwiML"}},
    )
    async def twilio(route: str, request: Request) -> Response:
        return await _receive("twilio", route, request, database, clock)

    @app.post("/events/whatsapp_business/{route}", response_model=MessagingCallbackReceipt)
    async def whatsapp(route: str, request: Request) -> Response:
        return await _receive("whatsapp_business", route, request, database, clock)

    @app.get("/events/whatsapp_business/{route}", response_class=PlainTextResponse)
    async def challenge(route: str, request: Request) -> Response:
        refused = refuser(database, "whatsapp_business", route, clock)
        bound = _current(database, "whatsapp_business", route)
        if bound is None:
            return refused("unknown binding", 404, "Unknown callback binding.")
        binding, _ = bound
        names = ("hub.mode", "hub.verify_token", "hub.challenge")
        if any(len(request.query_params.getlist(name)) != 1 for name in names):
            return refused(
                "ambiguous verification query", 400, "Invalid callback verification query."
            )
        try:
            query = MetaChallenge.model_validate(dict(request.query_params))
        except ValidationError:
            return refused(
                "invalid verification query", 400, "Invalid callback verification query."
            )
        expected = load_key_secrets(binding.connection_id).get("verification_token", "")
        if not expected or not hmac.compare_digest(
            expected.encode(), query.verification_token.encode()
        ):
            return refused("bad verification token", 403, "Callback verification was refused.")
        return PlainTextResponse(query.challenge)


def _current(
    database: sqlite3.Connection, provider: str, route: str
) -> tuple[messaging_bindings.Binding, Connection] | None:
    binding = messaging_bindings.for_route(provider, route)
    connection = find_connection(database, binding.connection_id) if binding else None
    if (
        binding is None
        or connection is None
        or connection.provider != provider
        or connection.state != "connected"
        or connection.atlas_supplied
        or connection.connected_at != binding.revision
        or binding.callback_url is None
        or switched_off(provider) is not None
    ):
        return None
    return binding, connection


async def _receive(
    provider: str,
    route: str,
    request: Request,
    database: sqlite3.Connection,
    clock: Callable[[], datetime],
) -> Response:
    refused = refuser(database, provider, route, clock)
    bound = _current(database, provider, route)
    if bound is None:
        return refused("unknown binding", 404, "Unknown callback binding.")
    binding, connection = bound
    raw = await callback_body.read(request, MOST_BYTES)
    if raw is None:
        return refused("too large", 413, "Callback body is too large.")
    private = load_key_secrets(connection.id)
    try:
        if provider == "twilio":
            query = request.scope.get("query_string", b"").decode("ascii")
            url = str(binding.callback_url).partition("?")[0] + ("?" + query if query else "")
            valid = twilio_messaging.verify_signature(url, raw, request.headers, private)
            if not valid:
                return refused("bad signature", 403, "Invalid callback signature.")
            decoded = twilio_messaging.events(raw)
        else:
            if not whatsapp_events.verify_signature(raw, request.headers, private):
                return refused("bad signature", 403, "Invalid callback signature.")
            decoded = whatsapp_events.events(raw, connection.settings)
        now = clock().timestamp()
        events = _checked(database, connection, provider, decoded, now)
    except ValidationError:
        return refused("invalid event", 400, "Invalid callback event data.")
    except (ValueError, TypeError, UnicodeError):
        return refused(
            "wrong assets or event time",
            403,
            "Callback data does not match the selected account, number or event time.",
        )
    if _current(database, provider, route) != bound:
        return refused(
            "changed binding", 403, "The callback connection changed during verification."
        )
    with transaction(database):
        inserted = [messaging_events.record(database, connection.id, event) for event in events]
        notices.taken(database, provider, now=now)
    if provider == "twilio":
        return Response("<Response/>", media_type="application/xml")
    return JSONResponse(
        MessagingCallbackReceipt(
            accepted=True, duplicate=bool(events) and not any(inserted)
        ).model_dump()
    )


def _checked(
    database: sqlite3.Connection,
    connection: Connection,
    provider: str,
    decoded: list[dict[str, Any]],
    now: float,
) -> list[dict[str, Any]]:
    if len(decoded) > 100:
        raise ValueError("Too many callback events")
    result: list[dict[str, Any]] = []
    for item in decoded:
        event = MessagingCallbackEvent.model_validate({**item, "received_at": now})
        if event.provider != provider:
            raise ValueError("Wrong event provider")
        if event.provider_time is not None and event.provider_time > now + 300:
            raise ValueError("Callback event time is in the future")
        record = event.model_dump(by_alias=True)
        if provider == "twilio":
            _twilio_assets(database, connection, record)
        else:
            phone = connection.settings.get("phone")
            if (event.direction == "inbound" and event.recipient != phone) or (
                event.direction == "status" and event.sender != phone
            ):
                raise ValueError("Wrong WhatsApp phone")
        result.append(record)
    return result


def _twilio_assets(
    database: sqlite3.Connection, connection: Connection, event: dict[str, Any]
) -> None:
    settings = connection.settings
    if event.get("account_sid") != settings.get("account_sid"):
        raise ValueError("Wrong Twilio account")
    number = settings.get("from_number")
    if event["direction"] == "inbound":
        if event["to"] != number or not event["from"]:
            raise ValueError("Wrong inbound number")
        return
    if not event["from"] or not event["to"]:
        sent = messaging_events.outbound(database, connection.id, event["message_id"])
        if sent is None or sent.get("from") != number:
            raise ValueError("Unknown outbound message")
        for name in ("from", "to"):
            if event[name] and event[name] != sent.get(name):
                raise ValueError("Different outbound message")
            event[name] = sent.get(name, "")
    if event["from"] != number or not event["to"]:
        raise ValueError("Wrong outbound number")
