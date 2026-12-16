"""What the side pane reads of a file the desktop can't draw from its bytes."""

from __future__ import annotations

import asyncio
import zipfile
from collections.abc import Sequence
from typing import TYPE_CHECKING

from atlas import pictures
from atlas.api import message_files
from atlas.api.contracts.approval_email import CardFileParams
from atlas.api.contracts.artifacts import (
    ArtifactSheetsResult,
    ArtifactTextResult,
    DriveState,
    SheetView,
)
from atlas.api.contracts.message_files import FilePictureResult, MessageFileParams
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.method_answers import rpc
from atlas.api.rpc_errors import RpcError
from atlas.approvals.approvals import CardRefused
from atlas.connections.clients import Sheets
from atlas.connections.files import FileContent
from atlas.integrations import file_text
from atlas.integrations.result_preview import preview
from atlas.store import message_files as stored

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection

_MOST_SHEET_ROWS = 10_000
_MOST_SHEET_COLUMNS = 100


async def words(content: bytes, media_type: str, name: str) -> ArtifactTextResult:
    """The file's words, cut to the preview's length. Raises RpcError for a kind with none (a
    picture) or a file the reader can't open."""
    try:
        text, truncated = await asyncio.to_thread(preview, content, media_type, name)
    except (ValueError, OSError, zipfile.BadZipFile) as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error
    return ArtifactTextResult(content=text, truncated=truncated)


async def sheets(content: bytes, media_type: str, name: str) -> ArtifactSheetsResult:
    """A workbook's sheets, read with the engine's workbook readers: calculated values as text,
    each sheet cut to the grid's size. Raises RpcError for a file that isn't a spreadsheet or
    one the reader can't open."""
    kind = file_text.readable(media_type, name)
    if kind not in (file_text.XLSX, file_text.XLS):
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "This file isn't a spreadsheet.")
    read = await asyncio.to_thread(file_text.extract, content, kind)
    if read.status == "failed":
        raise RpcError(RpcErrorCode.INVALID_PARAMS, read.problem or "Atlas couldn't read it.")
    return grid(read.sheets)


def grid(sheets: Sheets, drive_state: DriveState | None = None) -> ArtifactSheetsResult:
    """The sheets cut to the preview grid's size, as `artifact.sheets` answers them."""
    return ArtifactSheetsResult(
        sheets=[_sheet(title, rows) for title, rows in sheets], drive_state=drive_state
    )


async def picture(content: bytes, name: str) -> FilePictureResult:
    """The picture as the side pane draws it: the copy the model takes (`pictures.for_model`).
    Raises RpcError for bytes that aren't a picture Atlas can open."""
    try:
        drawn = await pictures.prepared(content)
    except pictures.Unreadable as unreadable:
        message = f"Atlas can't open {name}: {unreadable}."
        raise RpcError(RpcErrorCode.INVALID_PARAMS, message) from unreadable
    return FilePictureResult(media_type=drawn.media_type, data=drawn.data)


def _sheet(name: str, read: Sequence[Sequence[str]]) -> SheetView:
    rows = [_without_blank_end(row) for row in read]
    while rows and not rows[-1]:
        rows.pop()
    shown = [list(row[:_MOST_SHEET_COLUMNS]) for row in rows[:_MOST_SHEET_ROWS]]
    cut = len(rows) > _MOST_SHEET_ROWS or any(len(row) > _MOST_SHEET_COLUMNS for row in rows)
    return SheetView(name=name, rows=shown, truncated=cut)


def _without_blank_end(row: Sequence[str]) -> Sequence[str]:
    end = len(row)
    while end and not row[end - 1]:
        end -= 1
    return row[:end]


async def message_file_text(
    connection: RpcConnection, params: MessageFileParams
) -> ArtifactTextResult:
    file = message_files.sent_in(connection.database, params.session_id, params.file_id)
    return await words(stored.content(file), file.media_type, file.name)


async def message_file_sheets(
    connection: RpcConnection, params: MessageFileParams
) -> ArtifactSheetsResult:
    file = message_files.sent_in(connection.database, params.session_id, params.file_id)
    return await sheets(stored.content(file), file.media_type, file.name)


async def message_file_picture(
    connection: RpcConnection, params: MessageFileParams
) -> FilePictureResult:
    file = message_files.sent_in(connection.database, params.session_id, params.file_id)
    if not file.is_picture:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, f"{file.name} isn't a picture.")
    return await picture(stored.content(file), file.name)


async def _card_file(connection: RpcConnection, params: CardFileParams) -> FileContent:
    try:
        return await connection.accounts.desk.reads.attached(
            params.approval_id, params.index, params.name
        )
    except CardRefused as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error


async def card_file_text(connection: RpcConnection, params: CardFileParams) -> ArtifactTextResult:
    file = await _card_file(connection, params)
    return await words(file.content, file.mime_type, file.name)


async def card_file_sheets(
    connection: RpcConnection, params: CardFileParams
) -> ArtifactSheetsResult:
    file = await _card_file(connection, params)
    return await sheets(file.content, file.mime_type, file.name)


async def card_file_picture(connection: RpcConnection, params: CardFileParams) -> FilePictureResult:
    file = await _card_file(connection, params)
    return await picture(file.content, file.name)


FILE_READ_ANSWERS = (
    rpc(
        "message_file.text",
        message_file_text,
        (
            "A file the user sent in a chat as its words, read as data, for the side pane: a"
            " Word or PowerPoint file, a notebook or an email file. Refused (-32602) for a file"
            " not sent in that chat, or one with no words Atlas can read."
        ),
    ),
    rpc(
        "message_file.sheets",
        message_file_sheets,
        (
            "A workbook the user sent in a chat as its sheets, cut to the side pane's grid."
            " Refused (-32602) for a file not sent in that chat, or one that isn't a readable"
            " workbook."
        ),
    ),
    rpc(
        "message_file.picture",
        message_file_picture,
        (
            "A picture the user sent in a chat as the engine draws it for the side pane (the"
            " desktop can't draw an iPhone's HEIC or a TIFF): a JPEG, or a PNG with"
            " transparency, at most 2048 pixels on its long side. Refused (-32602) for a file"
            " not sent in that chat, one that isn't a picture, or one Atlas can't open."
        ),
    ),
    rpc(
        "approval.card_file_text",
        card_file_text,
        (
            "A card's file as its words, read as data, fetched as it would be to send: a Word"
            " or PowerPoint file, a notebook or an email file. Refused (invalid params) as"
            " approval.card_file is, and for a file with no words Atlas can read."
        ),
    ),
    rpc(
        "approval.card_file_sheets",
        card_file_sheets,
        (
            "A workbook a card sends as its sheets, cut to the side pane's grid, fetched as it"
            " would be to send. Refused (invalid params) as approval.card_file is, and for a"
            " file that isn't a readable workbook."
        ),
    ),
    rpc(
        "approval.card_file_picture",
        card_file_picture,
        (
            "A picture a card sends as the engine draws it for the side pane (the desktop can't"
            " draw an iPhone's HEIC or a TIFF), fetched as it would be to send. Refused"
            " (invalid params) as approval.card_file is, and for a file Atlas can't open as a"
            " picture."
        ),
    ),
)
