"""User setup of webhooks: returns a webhook secret once and exposes non-secret delivery history."""

from __future__ import annotations

import secrets
import uuid
from contextlib import suppress
from dataclasses import replace
from typing import TYPE_CHECKING

from atlas.api import event_choices
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.contracts.webhooks import (
    WebhookBindingView,
    WebhookChangeParams,
    WebhookCreateParams,
    WebhookField,
    WebhookHistoryEntry,
    WebhookHistoryResult,
    WebhookListParams,
    WebhookListResult,
    WebhookParams,
    WebhookSetupResult,
)
from atlas.api.method_answers import rpc
from atlas.api.rpc_errors import RpcError
from atlas.integrations import custom_webhooks, webhook_config
from atlas.integrations.route_broker import NotRouted, RouteBroker, route_broker_from_config
from atlas.store import routines
from atlas.store.db import transaction

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection


def _callback_url(connection: RpcConnection, route: str) -> str | None:
    path = "/events/custom/" + route
    if connection.public_address:
        return connection.public_address.rstrip("/") + path
    relay = connection.accounts.relay_broker
    if relay is not None and relay.public_url:
        return relay.public_url.rstrip("/") + path
    saved = webhook_config.load()
    if saved.public_url:
        return saved.public_url.rstrip("/") + path
    return None


def _active_broker(connection: RpcConnection) -> RouteBroker:
    if connection.accounts.instant is not None:
        return connection.accounts.instant.broker
    return route_broker_from_config()


def setup_result(
    route: str, binding: custom_webhooks.Binding, *, callback_url: str | None = None
) -> WebhookSetupResult:
    return WebhookSetupResult(
        route=route,
        path="/events/custom/" + route,
        secret=binding.secret,
        callback_url=callback_url,
    )


async def create(connection: RpcConnection, params: WebhookCreateParams) -> WebhookSetupResult:
    routine = routines.find(connection.database, params.routine_id)
    if routine is None or routine.deleted or routine.enabled:
        raise RpcError(
            RpcErrorCode.INVALID_PARAMS, "First save a disabled custom webhook workflow."
        )
    import json

    if json.loads(routine.trigger_json).get("source") != "custom.webhook":
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "Select custom.webhook for this workflow.")
    if len({field.name for field in params.fields}) != len(params.fields):
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "Select distinct webhook field names.")
    if len(custom_webhooks.for_routine(routine.id)) >= 4:
        raise RpcError(
            RpcErrorCode.INVALID_PARAMS, "This workflow already has four callback bindings."
        )
    route = uuid.uuid4().hex
    binding = custom_webhooks.Binding(
        routine.id,
        1,
        secrets.token_urlsafe(32),
        tuple(field.model_dump() for field in params.fields),
    )
    custom_webhooks.save(route, binding)
    callback_url = _callback_url(connection, route)
    broker = _active_broker(connection)
    if broker.present():
        with suppress(NotRouted):
            callback_url = await broker.route("custom", route, "custom:" + route)
    return setup_result(route, binding, callback_url=callback_url)


async def rotate(connection: RpcConnection, params: WebhookParams) -> WebhookSetupResult:
    binding = custom_webhooks.load(params.route)
    if binding is None:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "That webhook was removed.")
    binding = replace(binding, generation=binding.generation + 1, secret=secrets.token_urlsafe(32))
    custom_webhooks.save(params.route, binding)
    with transaction(connection.database):
        connection.database.execute(
            "UPDATE routines SET enabled=0,revision=revision+1 WHERE id=? AND deleted=0",
            (binding.routine_id,),
        )
        event_choices.fence(
            connection.agent,
            connection.database,
            binding.routine_id,
            connection.accounts.clock().timestamp(),
        )
    return setup_result(params.route, binding, callback_url=_callback_url(connection, params.route))


async def history(connection: RpcConnection, params: WebhookParams) -> WebhookHistoryResult:
    binding = custom_webhooks.load(params.route)
    if binding is None:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "That webhook was removed.")
    rows = connection.database.execute(
        "SELECT delivery_id,received_at,generation FROM "
        "custom_webhook_receipts WHERE route=? ORDER BY received_at DESC,delivery_id LIMIT 20",
        (params.route,),
    ).fetchall()
    return WebhookHistoryResult(
        verified=any(row[2] == binding.generation for row in rows),
        generation=binding.generation,
        deliveries=[
            WebhookHistoryEntry(delivery_id=row[0], received_at=row[1], generation=row[2])
            for row in rows
        ],
    )


async def listing(connection: RpcConnection, params: WebhookListParams) -> WebhookListResult:
    result: list[WebhookBindingView] = []
    for route, binding in custom_webhooks.for_routine(params.routine_id):
        verified = (
            connection.database.execute(
                "SELECT 1 FROM custom_webhook_receipts WHERE route=? AND generation=? LIMIT 1",
                (route, binding.generation),
            ).fetchone()
            is not None
        )
        result.append(
            WebhookBindingView(
                route=route,
                path="/events/custom/" + route,
                callback_url=_callback_url(connection, route),
                fields=[WebhookField.model_validate(field) for field in binding.fields],
                verified=verified,
                generation=binding.generation,
            )
        )
    return WebhookListResult(webhooks=result)


WEBHOOK_ANSWERS = (
    rpc(
        "webhook.list", listing, "Read declared webhook fields and verified state without secrets."
    ),
    rpc("webhook.create", create, "Configure a protected webhook and return its secret once."),
    rpc("webhook.rotate", rotate, "Rotate the private signing proof.", params=WebhookChangeParams),
    rpc("webhook.history", history, "Read non-secret verified delivery history."),
)
