"""Validated basic Graph notifications persist fixed subscription identities off the model path."""

import hmac
import sqlite3
from collections.abc import Callable
from datetime import datetime
from typing import cast

from fastapi import FastAPI, Request
from pydantic import ValidationError
from starlette.responses import JSONResponse, PlainTextResponse

from atlas.api import callback_body, graph_current, graph_notice_identity
from atlas.api import graph_lifecycle as lifecycle
from atlas.api.contracts.graph_events import GraphEnvelope, GraphReceipt
from atlas.api.graph_observers import position_key as graph_position_key
from atlas.api.notice_refusals import refuser
from atlas.integrations.graph_event_bindings import Binding, canonical_resource, load
from atlas.source_event_route import MOST_BYTES
from atlas.store import connections, gaps, jobs, notices, observations, offers, source_wakes
from atlas.store.db import transaction


def add_routes(app: FastAPI, database: sqlite3.Connection, clock: Callable[[], datetime]) -> None:
    @app.post("/events/graph/{route}", response_model=GraphReceipt)
    async def receive(
        route: str, request: Request
    ) -> GraphReceipt | JSONResponse | PlainTextResponse:
        binding = load(route)

        refused = refuser(database, "microsoft", route, clock)

        if binding is None:
            return refused("unknown binding", 404, "Unknown Graph binding.")
        token = request.query_params.get("validationToken")
        if token is not None:
            return PlainTextResponse(token[:4096])
        raw = await callback_body.read(request, MOST_BYTES)
        if raw is None:
            return refused("too large", 413, "Event body too large.")
        try:
            envelope = GraphEnvelope.model_validate_json(raw)
        except ValidationError:
            return refused("unreadable notification", 400, "Unsupported Graph notification.")
        account = connections.find_connection(database, binding.connection_id)
        if account is None or account.provider != "microsoft" or account.state != "connected":
            return refused(
                "the account is not connected", 403, "The account is no longer available."
            )
        for item in envelope.value:
            if (
                item.subscriptionId != binding.subscription_id
                or not hmac.compare_digest(item.clientState.encode(), binding.client_state.encode())
                or binding.tenant_id
                and item.tenantId != binding.tenant_id
                or not item.lifecycleEvent
                and canonical_resource(binding, item.resource or "", item.tenantId) is None
            ):
                # One item that isn't this binding's refuses the whole batch: it names which.
                return refused(
                    "another subscription or resource",
                    403,
                    "Wrong subscription or resource.",
                    detail=f"subscription {item.subscriptionId}, resource {item.resource or ''}",
                )
        now, duplicates = clock().timestamp(), 0
        notices.taken(database, "microsoft", now=now)
        with transaction(database):
            for item in envelope.value:
                key = graph_position_key(route, binding)
                source_wakes.wake(database, account.id, key, now)
                if item.lifecycleEvent:
                    lifecycle.receive(database, account.id, key, item.lifecycleEvent, now)
                    _transcripts_lapsed(database, account.id, binding, item.lifecycleEvent, now)
                    continue
                resource = (
                    canonical_resource(binding, item.resource or "", item.tenantId)
                    or binding.resource
                )
                if binding.product == "drive":
                    continue
                if binding.product == "mail" and observations.noticed(
                    database, "graph.mail", account.id, resource, by_reader=True
                ):
                    # The reader already kept this message: the notice is the same change.
                    continue
                version = graph_notice_identity.version(
                    database, account.id, key, resource, item, now
                )
                echo = binding.product == "mail" and graph_current.atlas_send(
                    database, account.id, resource
                )
                receipt = observations.receive(
                    database,
                    observations.Observation(
                        cast(observations.ObservationSource, "graph." + binding.product),
                        account.id,
                        resource,
                        version,
                        now,
                        {
                            "route": route,
                            "binding_revision": binding.revision,
                            "account_grants": observations.grants_of(account),
                            "subtype": item.changeType,
                            "complete_history": False,
                            "known_atlas_send": echo,
                        },
                    ),
                    now,
                )
                if echo:
                    observations.cancel(database, receipt.observation, why="Atlas's own send")
                elif binding.product == "mail" and not receipt.duplicate:
                    # New mail may answer offered times: the offers job reads it now.
                    jobs.set_due_now(database, offers.JOB, now=now)
                duplicates += int(receipt.duplicate)
        return JSONResponse(
            GraphReceipt(accepted=True, duplicates=duplicates).model_dump(), status_code=202
        )


def _transcripts_lapsed(
    database: sqlite3.Connection, account_id: str, binding: Binding, event: str, now: float
) -> None:
    """Transcripts only come by notice: those Graph didn't send while its notices lapsed are not
    read, a Gap no read recovers."""
    if binding.product != "transcripts" or event not in {"missed", "subscriptionRemoved"}:
        return
    gaps.record(
        database,
        gaps.Gap(
            account_id,
            "microsoft",
            "transcripts",
            binding.resource,
            now,
            now,
            f"Graph's transcript notices lapsed ({event}); transcripts sent meanwhile aren't read",
            "no",
        ),
        now=now,
    )
