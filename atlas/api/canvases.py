"""`canvas.get` and `canvas.refresh`: the Canvas a file card names, with its live values."""

import base64
import json
import sqlite3
from collections.abc import Callable
from datetime import datetime
from typing import Protocol

from atlas.api import canvas_live
from atlas.api.contracts.canvases import (
    CanvasAllowLiveParams,
    CanvasDiffParams,
    CanvasDiffResult,
    CanvasFeedbackParams,
    CanvasFeedbackResult,
    CanvasGetParams,
    CanvasGetResult,
    CanvasImageParams,
    CanvasImageResult,
    CanvasImageView,
    CanvasLinkedRoutine,
    CanvasParams,
    CanvasRefreshResult,
    CanvasVersionEntry,
    CanvasVersionsResult,
    CanvasView,
)
from atlas.api.method_answers import rpc
from atlas.api.version_diff import diff_versions
from atlas.memory.store import MemoryStore
from atlas.store import canvas_images, canvases
from atlas.tools import canvas_sources, registry
from atlas.tools.canvas_sources import Json
from atlas.tools.services import DeviceLine, ProviderAccess
from atlas.tools.tool_context import ServiceContext


class Connection(Protocol):
    @property
    def database(self) -> sqlite3.Connection: ...


class Accounts(Protocol):
    @property
    def providers(self) -> ProviderAccess | None: ...
    @property
    def clock(self) -> Callable[[], datetime]: ...


class Reading(Connection, Protocol):
    @property
    def accounts(self) -> Accounts: ...
    @property
    def devices(self) -> DeviceLine | None: ...


def _shown(database: sqlite3.Connection, file_id: str) -> canvases.Canvas | None:
    version = canvases.of_file(database, file_id)
    found = canvases.find(database, version.canvas_id) if version else None
    return found if found is not None and found.current is not None else None


def _declared_source(source: str) -> list[canvas_sources.Source]:
    try:
        return canvas_sources.declared(source)
    except canvas_sources.Refused:
        return []


def _declared(found: canvases.Canvas) -> list[canvas_sources.Source]:
    assert found.current is not None
    return _declared_source(found.current.source)


def _linked_routine(item: canvases.LinkedRoutine) -> CanvasLinkedRoutine:
    return CanvasLinkedRoutine(
        id=item.id,
        name=item.name,
        enabled=item.enabled,
        schedule=item.schedule,
        last_run_at=item.last_run_at,
        last_updated_at=item.last_updated_at,
    )


async def get(connection: Connection, params: CanvasGetParams) -> CanvasGetResult:
    found = _shown(connection.database, params.file_id)
    if found is None or found.current is None:
        return CanvasGetResult(canvas=None)
    target = (
        found.current
        if params.version is None
        else canvases.version(connection.database, found.id, params.version)
    )
    if target is None:
        return CanvasGetResult(canvas=None)
    declared = _declared_source(target.source)
    linked, updated_by = canvases.routine_links(
        connection.database,
        found.id,
        version_file_id=target.file_id,
        version_created_at=target.created_at,
        latest=params.version is None or target.version == found.current.version,
    )
    return CanvasGetResult(
        canvas=CanvasView(
            canvas_id=found.id,
            title=found.title,
            version=target.version,
            module=target.module,
            file_id=target.file_id,
            updated_at=found.updated_at if params.version is None else target.created_at,
            sources=canvas_live.views(connection.database, found.id, declared),
            images=[
                CanvasImageView(name=each.name, media_type=each.media_type, digest=each.digest)
                for each in canvas_images.listed(connection.database, found.id)
            ],
            live_consent=canvas_live.consent_state(connection.database, found.id, declared),
            feedback=(
                found.feedback.rating
                if found.feedback is not None and found.feedback.version == target.version
                else None
            ),
            linked_routines=[_linked_routine(item) for item in linked],
            updated_by_routine=_linked_routine(updated_by) if updated_by is not None else None,
        )
    )


async def versions(connection: Connection, params: CanvasParams) -> CanvasVersionsResult:
    found = _shown(connection.database, params.file_id)
    if found is None:
        return CanvasVersionsResult(canvas_id=None, versions=[])
    history = canvases.versions(connection.database, found.id)
    return CanvasVersionsResult(
        canvas_id=found.id,
        versions=[
            CanvasVersionEntry(
                version=item.version,
                file_id=item.file_id,
                updated_at=item.created_at,
            )
            for item in history
        ],
    )


async def diff(connection: Connection, params: CanvasDiffParams) -> CanvasDiffResult:
    found = _shown(connection.database, params.file_id)
    if found is None:
        return CanvasDiffResult(diff=None)
    before = canvases.version(connection.database, found.id, params.from_version)
    after = canvases.version(connection.database, found.id, params.to_version)
    if before is None or after is None:
        return CanvasDiffResult(diff=None)
    return CanvasDiffResult(
        diff=diff_versions(
            before.source,
            after.source,
            from_version=before.version,
            to_version=after.version,
        )
    )


async def image(connection: Connection, params: CanvasImageParams) -> CanvasImageResult:
    """One picture the Canvas holds, for the side pane to hand its frame."""
    held = canvas_images.content(connection.database, params.canvas_id, params.name)
    if held is None:
        return CanvasImageResult(media_type=None, data=None)
    kind, picture = held
    return CanvasImageResult(media_type=kind, data=base64.b64encode(picture).decode())


def _reader(connection: Reading) -> canvas_live.Read:
    clock = connection.accounts.clock
    reading = registry.ToolContext(
        session_id="",
        memory=MemoryStore(clock=clock),
        database=connection.database,
        clock=clock,
        services=ServiceContext(
            providers=connection.accounts.providers, devices=connection.devices
        ),
    )

    async def read(tool: str, arguments: dict[str, Json]) -> str:
        outcome = await registry.dispatch(
            tool, json.dumps(arguments), reading, offered=frozenset({tool})
        )
        return outcome.output

    return read


async def refresh(connection: Reading, params: CanvasParams) -> CanvasRefreshResult:
    found = _shown(connection.database, params.file_id)
    if found is None:
        return CanvasRefreshResult(sources=[], refreshed_at=None)
    declared = _declared(found)
    clock = connection.accounts.clock
    at = await canvas_live.refresh(
        connection.database, found.id, declared, _reader(connection), lambda: clock().timestamp()
    )
    return CanvasRefreshResult(
        sources=canvas_live.views(connection.database, found.id, declared), refreshed_at=at
    )


async def allow_live(connection: Reading, params: CanvasAllowLiveParams) -> CanvasRefreshResult:
    found = _shown(connection.database, params.file_id)
    if found is None:
        return CanvasRefreshResult(sources=[], refreshed_at=None)
    declared = _declared(found)
    clock = connection.accounts.clock
    at = await canvas_live.allow_live(
        connection.database, found.id, declared, _reader(connection), lambda: clock().timestamp()
    )
    return CanvasRefreshResult(
        sources=canvas_live.views(connection.database, found.id, declared), refreshed_at=at
    )


async def feedback(connection: Reading, params: CanvasFeedbackParams) -> CanvasFeedbackResult:
    found = _shown(connection.database, params.file_id)
    if found is None or found.current is None:
        return CanvasFeedbackResult(feedback=None)
    canvases.set_feedback(
        connection.database,
        found.id,
        rating=params.rating,
        version=found.current.version,
        now=connection.accounts.clock().timestamp(),
    )
    return CanvasFeedbackResult(feedback=params.rating)


CANVAS_ANSWERS = (
    rpc(
        "canvas.get",
        get,
        (
            "The Canvas a file card names, at its newest or requested version, "
            "with its live sources' values."
        ),
    ),
    rpc("canvas.versions", versions, "Every compiled version of the Canvas a file card names."),
    rpc("canvas.diff", diff, "Bounded unified source diff between two versions of a Canvas."),
    rpc(
        "canvas.refresh",
        refresh,
        ("Read the Canvas's connector sources with the user's connections, at most every 2 s."),
    ),
    rpc(
        "canvas.allow_live",
        allow_live,
        ("Record consent for the Canvas's live connector sources and read them immediately."),
    ),
    rpc(
        "canvas.feedback",
        feedback,
        ("Record or clear Good/Bad page feedback for the Canvas's current version."),
    ),
    rpc("canvas.image", image, "One picture the Canvas holds, as base64."),
)
