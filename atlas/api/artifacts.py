"""Authenticated publication and bounded downloads of retained cloud results; a Drive file's read
as it is now (drive_reads.py)."""

import base64
import json
import sqlite3
import time
from collections.abc import Awaitable, Callable
from dataclasses import asdict
from datetime import datetime
from typing import Protocol

import httpx

from atlas import config
from atlas.api import drive_reads, file_reads, office_pages
from atlas.api.contracts.artifacts import (
    ArtifactChangeParams,
    ArtifactDeleteResult,
    ArtifactDriveResult,
    ArtifactGetResult,
    ArtifactListParams,
    ArtifactListResult,
    ArtifactParams,
    ArtifactPreviewResult,
    ArtifactPublishParams,
    ArtifactReadParams,
    ArtifactReadResult,
    ArtifactSheetsResult,
    ArtifactTextResult,
    ArtifactView,
    DriveFileView,
    DrivePlaceView,
)
from atlas.api.contracts.drawn_pictures import (
    PictureDraftParams,
    PictureDraftResult,
    PictureDraftView,
    PictureParts,
    PicturePartsResult,
)
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.method_answers import rpc
from atlas.api.routines import Connection
from atlas.api.rpc_errors import RpcError
from atlas.connections import files
from atlas.connections.drive_placing import NotPlaced, office_kind, place_noted, unplaced
from atlas.connections.reach import Using, reachable
from atlas.integrations.cloud_computer import CloudComputerError
from atlas.integrations.cloud_computer_config import whole_cloud_computer
from atlas.integrations.errors import ProviderError
from atlas.integrations.providers import Providers
from atlas.published_results import publish_cloud_file
from atlas.store import (
    canvases,
    chat_areas,
    docs,
    document_checks,
    document_sources,
    drive_files,
    home_moves,
    published_files,
    tasks,
)
from atlas.tools import draw_picture
from atlas.work_areas import WorkArea

_UNSET = object()


async def publish_task_file(
    connection: Connection,
    params: ArtifactPublishParams,
) -> ArtifactGetResult:
    task = tasks.find(connection.database, params.task_id)
    computer = whole_cloud_computer(connection.accounts.cloud_computer)
    if task is None or task.superseded or computer is None:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "Choose a retained task on the cloud computer.")
    try:
        file = await publish_cloud_file(
            connection.database,
            computer,
            task,
            params.path,
            params.expected_digest,
            connection.accounts.clock().timestamp(),
        )
    except (ValueError, OSError, CloudComputerError) as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error
    return ArtifactGetResult(file=view(connection.database, file))


async def list_files(connection: Connection, params: ArtifactListParams) -> ArtifactListResult:
    limit, used = config.cloud_capabilities().published_bytes, published_files.used_bytes()
    files = published_files.list_files(connection.database, params.session_id, params.reply_id)
    roots = published_files.root_sessions(connection.database)
    areas = chat_areas.areas(connection.database, (roots.get(f.id, f.session_id) for f in files))
    return ArtifactListResult(
        files=[
            view(
                connection.database,
                f,
                roots.get(f.id),
                area=areas.get(roots.get(f.id, f.session_id)),
            )
            for f in files
        ],
        used_bytes=used,
        limit_bytes=limit,
        warning=used >= limit * 0.8,
        home_projects=sorted(home_moves.moved_folders(connection.database)),
    )


async def get_file(connection: Connection, params: ArtifactParams) -> ArtifactGetResult:
    file = published_files.find(connection.database, params.id)
    return ArtifactGetResult(file=view(connection.database, file) if file else None)


async def read_file(
    connection: drive_reads.Reading, params: ArtifactReadParams
) -> ArtifactReadResult:
    """A chunk of the file to download: of a Drive file, the Office file it is now, else the
    version Atlas made, with its `drive_state` (drive_reads.py)."""
    file = published_files.find(connection.database, params.id)
    if file is not None and drive_files.find(connection.database, file.id) is not None:
        return await _chunk(
            connection, params, "office", lambda: drive_reads.office(connection, file)
        )
    try:
        content, eof = published_files.read(
            connection.database,
            params.id,
            params.offset,
            params.limit,
        )
    except (ValueError, OSError) as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error
    assert file is not None
    return ArtifactReadResult(
        data=base64.b64encode(content).decode(),
        next_offset=params.offset + len(content),
        eof=eof,
        digest=file.digest,
        size=file.size,
        name=file.name,
    )


async def _chunk(
    connection: drive_reads.Reading,
    params: ArtifactReadParams,
    form: drive_reads.Form,
    read: Callable[[], Awaitable[drive_reads.Read]],
) -> ArtifactPreviewResult:
    try:
        view = await connection.views.chunk(params.id, form, params.offset, read)
    except office_pages.StillDrawing as error:
        raise RpcError(RpcErrorCode.UNAVAILABLE, str(error)) from error
    except (ValueError, OSError) as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error
    if params.offset > len(view.content):
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "This offset is outside the file.")
    chunk = view.content[params.offset : params.offset + params.limit]
    end = params.offset + len(chunk)
    if end == len(view.content):
        connection.views.done(params.id, form)
    return ArtifactPreviewResult(
        data=base64.b64encode(chunk).decode(),
        next_offset=end,
        eof=end == len(view.content),
        digest=view.digest,
        size=len(view.content),
        drive_state=view.drive_state,
        name=view.name,
    )


async def delete_file(connection: Connection, params: ArtifactParams) -> ArtifactDeleteResult:
    return ArtifactDeleteResult(deleted=published_files.delete(connection.database, params.id))


async def text_preview(connection: Connection, params: ArtifactParams) -> ArtifactTextResult:
    file = published_files.find(connection.database, params.id)
    if file is None:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "This file is no longer kept.")
    try:
        content = _whole(connection.database, file)
    except (ValueError, OSError) as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error
    return await file_reads.words(content, file.media_type, file.name)


async def sheets(connection: drive_reads.Reading, params: ArtifactParams) -> ArtifactSheetsResult:
    """A published spreadsheet's sheets: its Drive file's as they are now, else read from the kept
    copy (`file_reads.sheets`), with its `drive_state`."""
    file = published_files.find(connection.database, params.id)
    if file is None:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "This file is no longer kept.")
    found = file

    async def kept() -> ArtifactSheetsResult:
        try:
            content = _whole(connection.database, found)
        except (ValueError, OSError) as error:
            raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error
        return await file_reads.sheets(content, found.media_type, found.name)

    placed = drive_files.find(connection.database, file.id)
    if placed is None or office_kind(file.name) != "spreadsheet":
        return await kept()
    return await drive_reads.sheets(connection, file, placed, kept)


def _whole(database: sqlite3.Connection, file: published_files.PublishedFile) -> bytes:
    return published_files.whole(database, file)


def view(
    database: sqlite3.Connection,
    file: published_files.PublishedFile,
    root_session_id: str | None = None,
    *,
    area: WorkArea | None | object = _UNSET,
) -> ArtifactView:
    """A published file as every listing of it shows it: its root session when a Subagent made it
    (read here unless the caller knows it), its checks, and its Drive file or why it has none."""
    checks = document_checks.read(database, file.id)
    placed = drive_files.find(database, file.id)
    shown = {k: v for k, v in asdict(file).items() if k in ArtifactView.model_fields}
    root = root_session_id or published_files.root_sessions(database, file.id).get(
        file.id, file.session_id
    )
    resolved_area = chat_areas.area_of(database, root) if area is _UNSET else area
    return ArtifactView.model_validate(
        {
            **shown,
            "root_session_id": root if root != file.session_id else None,
            "area": resolved_area,
            "verification": json.loads(checks) if checks else None,
            "drive_file": _drive_file_view(placed) if placed else None,
            "drive_problem": (
                "removed"
                if placed and placed.removed_at is not None
                else drive_files.problem(database, file.id)
            ),
            "storyboard": bool((document_sources.of(database, file.id) or {}).get("storyboard")),
            "version_of": _version_of(database, file),
        }
    )


def _version_of(database: sqlite3.Connection, file: published_files.PublishedFile) -> str | None:
    if file.kind == "doc":
        return docs.of_file(database, file.id)
    version = canvases.of_file(database, file.id) if file.kind == "canvas" else None
    return version.canvas_id if version else None


def _drive_file_view(placed: drive_files.DriveFile) -> DriveFileView:
    return DriveFileView(
        provider=placed.provider, account=placed.account, app=placed.app, link=placed.link
    )


async def pdf_preview(
    connection: drive_reads.Reading, params: ArtifactReadParams
) -> ArtifactPreviewResult:
    """A chunk of the PDF a preview draws: a Drive file's pages as it is now, else the PDF Atlas
    made of its version (`office_pages.pages`), with its `drive_state`."""
    placed = drive_files.find(connection.database, params.id)
    one_offs = connection.loops.one_offs
    if placed is not None:
        asked = time.monotonic()  # real clock: the read's time limit, which the drawing shares

        def drawn() -> Awaitable[tuple[bytes, str]]:
            # real clock: the read's time limit, which the drawing shares
            left = office_pages.WAIT_SECONDS - (time.monotonic() - asked)
            return office_pages.pages(connection.database, params.id, one_offs, wait=left)

        return await _chunk(
            connection, params, "pages", lambda: drive_reads.pages(connection, placed, drawn)
        )
    try:
        content, digest = await office_pages.pages(connection.database, params.id, one_offs)
        if params.offset > len(content):
            raise ValueError("This preview offset is outside the file.")
        chunk = content[params.offset : params.offset + params.limit]
        return ArtifactPreviewResult(
            data=base64.b64encode(chunk).decode(),
            next_offset=params.offset + len(chunk),
            eof=params.offset + len(chunk) == len(content),
            digest=digest,
            size=len(content),
        )
    except office_pages.StillDrawing as error:
        raise RpcError(RpcErrorCode.UNAVAILABLE, str(error)) from error
    except (ValueError, OSError) as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error


class _DriveAccounts(Protocol):
    @property
    def providers(self) -> Providers: ...
    @property
    def clock(self) -> Callable[[], datetime]: ...


class _DriveConnection(Protocol):
    @property
    def database(self) -> sqlite3.Connection: ...
    @property
    def accounts(self) -> _DriveAccounts: ...


async def save_to_drive(
    connection: _DriveConnection, params: ArtifactParams
) -> ArtifactDriveResult:
    """The published file as a new file in the user's first connected drive that allows it (Google
    Drive or OneDrive, in the order the user connected them): a spreadsheet, document or deck that
    isn't a Drive file yet becomes one, as the publish step places it (`drive_placing.unplaced`);
    any other file is a copy."""
    using = Using(connection.database, connection.accounts.providers, connection.accounts.clock)
    drive = next((r for r in reachable(using, "files") if r.allows("files")), None)
    if drive is None:
        return ArtifactDriveResult(refused="no_drive")
    file = published_files.find(connection.database, params.id)
    if file is None:
        return ArtifactDriveResult(refused="file_missing")
    try:
        content = _whole(connection.database, file)
        if unplaced(drive, connection.database, file):
            placed = await place_noted(drive, connection.database, file, content)
            url = placed.drive_file.link
        else:
            url = await files.save(drive, file.name, file.media_type, content)
    except (ValueError, OSError):
        return ArtifactDriveResult(refused="file_missing")
    except (ProviderError, httpx.HTTPError, NotPlaced):
        return ArtifactDriveResult(refused="place_failed")
    provider = "google" if drive.connection.provider == "google" else "microsoft"
    return ArtifactDriveResult(place=DrivePlaceView(provider=provider, url=url))


async def picture_parts(connection: Connection, params: ArtifactParams) -> PicturePartsResult:
    """What the user can point at in a picture Atlas drew in code."""
    kept = published_files.parts_of(connection.database, params.id)
    if kept is None:
        return PicturePartsResult(parts=None)
    try:
        words = published_files.whole(connection.database, kept)
        return PicturePartsResult(parts=PictureParts.model_validate_json(words))
    except (ValueError, OSError):
        return PicturePartsResult(parts=None)


async def picture_draft(connection: Connection, params: PictureDraftParams) -> PictureDraftResult:
    """The drawing a chat is working on, so the user sees it come along."""
    del connection
    draft = draw_picture.draft_of(params.session_id)
    return PictureDraftResult(
        draft=draft and PictureDraftView(number=draft.number, jpeg=draft.jpeg, job=draft.job)
    )


ARTIFACT_ANSWERS = (
    rpc("artifact.publish", publish_task_file, "Publish a retained task file."),
    rpc("artifact.list", list_files, "Retained results without waking EC2."),
    rpc("artifact.get", get_file, "Published file metadata."),
    rpc("artifact.text", text_preview, "A bounded data-only text preview."),
    rpc(
        "artifact.read",
        read_file,
        "A bounded published file chunk; a Drive file's Office file as it is now.",
    ),
    rpc(
        "artifact.picture_draft",
        picture_draft,
        "The picture a chat is drawing in code now, as its latest draft came out.",
    ),
    rpc(
        "artifact.picture_parts",
        picture_parts,
        "The named parts of a picture Atlas drew in code, and where each is.",
    ),
    rpc(
        "artifact.preview",
        pdf_preview,
        "Retained PDF preview chunk; a Drive file's pages as it is now.",
    ),
    rpc(
        "artifact.sheets",
        sheets,
        (
            "A published spreadsheet's sheets as their cells show (a Drive file's now), cut to"
            " the preview's grid."
        ),
    ),
    rpc(
        "artifact.delete",
        delete_file,
        "Explicitly delete a published result.",
        params=ArtifactChangeParams,
    ),
    rpc(
        "artifact.save_to_drive",
        save_to_drive,
        "Save a published file to the user's connected Drive or OneDrive; its link.",
        params=ArtifactChangeParams,
    ),
)
