"""Durable user-managed references over /ws: references.list, references.add, references.remove,
and references.read (`atlas.store.references`)."""

from __future__ import annotations

import base64
import binascii
from typing import TYPE_CHECKING

from atlas.api.contracts.references import (
    ReferenceAddParams,
    ReferenceAddResult,
    ReferenceListParams,
    ReferenceListResult,
    ReferenceReadParams,
    ReferenceReadResult,
    ReferenceRemoveParams,
    ReferenceRemoveResult,
    ReferenceView,
)
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.method_answers import rpc
from atlas.api.rpc_errors import RpcError
from atlas.store import references
from atlas.store.references import MAX_REFERENCE_FILE_BYTES, NewReference, ReferenceItem

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection

_MAX_BASE64_CHARS = ((MAX_REFERENCE_FILE_BYTES + 2) // 3) * 4 + 64


async def listing(connection: RpcConnection, _: ReferenceListParams) -> ReferenceListResult:
    items = references.list_references(connection.database)
    return ReferenceListResult(references=[_view(item) for item in items])


async def add(connection: RpcConnection, params: ReferenceAddParams) -> ReferenceAddResult:
    file_bytes: bytes | None = None
    if params.kind == "file":
        file_bytes = _decode_file(params.file_base64)
    try:
        item = references.add_reference(
            connection.database,
            NewReference(
                kind=params.kind,
                title=params.title,
                url=params.url,
                content=params.text,
                file_name=params.file_name,
                file_bytes=file_bytes,
                note=params.note,
                topics=params.topics,
            ),
            now=connection.now(),
        )
    except ValueError as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error
    return ReferenceAddResult(reference=_view(item))


async def remove(connection: RpcConnection, params: ReferenceRemoveParams) -> ReferenceRemoveResult:
    removed = references.remove_reference(connection.database, params.id)
    return ReferenceRemoveResult(removed=removed)


async def read(connection: RpcConnection, params: ReferenceReadParams) -> ReferenceReadResult:
    item = references.find_reference(connection.database, params.id)
    if item is None:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "That reference is no longer saved.")
    try:
        loaded = references.read_reference_content(item)
    except (OSError, ValueError) as error:
        raise RpcError(RpcErrorCode.UNAVAILABLE, str(error)) from error
    return ReferenceReadResult(
        reference=_view(item),
        content=loaded.content,
        is_binary=loaded.is_binary,
    )


def _decode_file(encoded: str | None) -> bytes:
    raw = (encoded or "").strip()
    if not raw:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "File data is required for an uploaded file.")
    if len(raw) > _MAX_BASE64_CHARS:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "File exceeds the 5 MB reference limit.")
    try:
        data = base64.b64decode(raw, validate=True)
    except (binascii.Error, ValueError) as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "File data must be valid base64.") from error
    if len(data) == 0:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "That file is empty.")
    if len(data) > MAX_REFERENCE_FILE_BYTES:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "File exceeds the 5 MB reference limit.")
    return data


def _view(item: ReferenceItem) -> ReferenceView:
    return ReferenceView(
        id=item.id,
        kind=item.kind,
        title=item.title,
        url=item.url,
        note=item.note,
        topics=list(item.topics),
        file_name=item.file_name,
        bytes=item.bytes,
        created_at=item.created_at,
        updated_at=item.updated_at,
        preview=references.preview_of(item),
    )


REFERENCE_ANSWERS = (
    rpc(
        "references.list",
        listing,
        "Every saved reference under What Atlas knows, newest first.",
    ),
    rpc(
        "references.add",
        add,
        "Save a link, uploaded file, or pasted text reference.",
    ),
    rpc(
        "references.remove",
        remove,
        "Remove a saved reference and any stored file.",
    ),
    rpc(
        "references.read",
        read,
        "Read a saved reference's full content or file metadata.",
    ),
)
