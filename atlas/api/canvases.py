"""`canvas.get`: the Canvas a file card names, at its newest version, with its live sources'
values, for the side pane's sealed frame (.scratch/files-and-documents/issues/16); and
`canvas.refresh`, which reads its connector sources with the user's own connections as it opens
and on Refresh (.scratch/live-pages/issues/01)."""

import base64
import json
import sqlite3
from collections.abc import Callable
from datetime import datetime
from typing import Protocol

from atlas.api import canvas_live
from atlas.api.contracts.canvases import (
    CanvasGetResult,
    CanvasImageParams,
    CanvasImageResult,
    CanvasImageView,
    CanvasParams,
    CanvasRefreshResult,
    CanvasView,
)
from atlas.api.contracts.registry_files import CANVAS_GET, CANVAS_IMAGE, CANVAS_REFRESH
from atlas.api.method_answers import answered_by
from atlas.memory.store import MemoryStore
from atlas.store import canvas_images, canvases
from atlas.tools import canvas_sources, registry
from atlas.tools.canvas_sources import Json


class Connection(Protocol):
    @property
    def database(self) -> sqlite3.Connection: ...


class Accounts(Protocol):
    @property
    def providers(self) -> object: ...
    @property
    def clock(self) -> Callable[[], datetime]: ...


class Reading(Connection, Protocol):
    @property
    def accounts(self) -> Accounts: ...
    @property
    def devices(self) -> object: ...


def _shown(database: sqlite3.Connection, file_id: str) -> canvases.Canvas | None:
    version = canvases.of_file(database, file_id)
    found = canvases.find(database, version.canvas_id) if version else None
    return found if found is not None and found.current is not None else None


def _declared(found: canvases.Canvas) -> list[canvas_sources.Source]:
    """The sources the showing version declares; a version written before the block's rules
    changed that no longer keeps them declares none."""
    assert found.current is not None
    try:
        return canvas_sources.declared(found.current.source)
    except canvas_sources.Refused:
        return []


async def get(connection: Connection, params: CanvasParams) -> CanvasGetResult:
    found = _shown(connection.database, params.file_id)
    if found is None or found.current is None:
        return CanvasGetResult(canvas=None)
    newest = found.current
    return CanvasGetResult(
        canvas=CanvasView(
            canvas_id=found.id,
            title=found.title,
            version=newest.version,
            module=newest.module,
            file_id=newest.file_id,
            updated_at=found.updated_at,
            sources=canvas_live.views(connection.database, found.id, _declared(found)),
            images=[
                CanvasImageView(name=each.name, media_type=each.media_type, digest=each.digest)
                for each in canvas_images.listed(connection.database, found.id)
            ],
        )
    )


async def image(connection: Connection, params: CanvasImageParams) -> CanvasImageResult:
    """One picture the Canvas holds, for the side pane to hand its frame."""
    held = canvas_images.content(connection.database, params.canvas_id, params.name)
    if held is None:
        return CanvasImageResult(media_type=None, data=None)
    kind, picture = held
    return CanvasImageResult(media_type=kind, data=base64.b64encode(picture).decode())


async def refresh(connection: Reading, params: CanvasParams) -> CanvasRefreshResult:
    found = _shown(connection.database, params.file_id)
    if found is None:
        return CanvasRefreshResult(sources=[], refreshed_at=None)
    declared = _declared(found)
    clock = connection.accounts.clock
    reading = registry.ToolContext(
        session_id="",
        memory=MemoryStore(),
        database=connection.database,
        providers=connection.accounts.providers,
        devices=connection.devices,
        clock=clock,
    )

    async def read(tool: str, arguments: dict[str, Json]) -> str:
        outcome = await registry.dispatch(
            tool, json.dumps(arguments), reading, offered=frozenset({tool})
        )
        return outcome.output

    at = await canvas_live.refresh(
        connection.database, found.id, declared, read, lambda: clock().timestamp()
    )
    return CanvasRefreshResult(
        sources=canvas_live.views(connection.database, found.id, declared), refreshed_at=at
    )


CANVAS_ANSWERS = (
    answered_by(CANVAS_GET, get),
    answered_by(CANVAS_REFRESH, refresh),
    answered_by(CANVAS_IMAGE, image),
)
