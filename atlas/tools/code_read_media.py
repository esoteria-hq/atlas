"""Image and PDF workspace reading helpers for `CodeRead` (local and remote device paths)."""

from __future__ import annotations

import asyncio
import base64
import binascii
from dataclasses import dataclass
from pathlib import Path

from atlas import pictures
from atlas.integrations import file_text
from atlas.tools import code_local_exec
from atlas.tools.code_local_exec import WorkspaceBoundaryError
from atlas.tools.declarations import JsonObject
from atlas.tools.file_words import file_words
from atlas.tools.tool_context import LookFailed, ToolContext
from atlas.tools.tool_outcome import tool_error

_IMAGE_LOOK_PROMPT = "Describe what this picture shows in detail, quoting any words in it exactly."
_DATA_URI_BASE64_SEP = ";base64,"


@dataclass(frozen=True)
class MediaReadOptions:
    """Bounded slicing and inspection parameters for a `CodeRead` call."""

    start_line: int
    limit: int
    pages: str | None = None
    question: str | None = None


def decode_media_data_uri(content: object) -> tuple[str, bytes] | None:
    """Decode a `data:image/*;base64,...` or `data:application/pdf;base64,...` payload."""
    if not isinstance(content, str) or not content.startswith("data:"):
        return None
    header, sep, payload = content.partition(_DATA_URI_BASE64_SEP)
    if not sep or not payload:
        return None
    mime = header[5:].strip().lower()
    if not (mime.startswith("image/") or mime == file_text.PDF):
        return None
    try:
        return mime, base64.b64decode(payload, validate=True)
    except (ValueError, binascii.Error):
        return None


async def read_image_bytes(
    rel: str,
    raw: bytes,
    context: ToolContext,
    *,
    question: str | None,
) -> JsonObject | str:
    """Prepare image bytes and inspect them through Atlas's shared vision path."""
    try:
        prepared = await pictures.prepared(raw)
    except pictures.Unreadable as err:
        return tool_error(f"Could not read image {rel}: {err}.")
    look_at = context.services.look_at
    if look_at is None:
        return tool_error("Atlas can't look at pictures here.")
    prompt = (
        f"{_IMAGE_LOOK_PROMPT}\n\nQuestion about the picture: {question}"
        if question
        else _IMAGE_LOOK_PROMPT
    )
    try:
        seen = await look_at(prepared, prompt, rep_file=True)
    except LookFailed as err:
        return tool_error(str(err))
    line_count = len(seen.splitlines())
    return {
        "path": rel,
        "kind": "image",
        "media_type": prepared.media_type,
        "content": seen,
        "picture": seen,
        "total_lines": line_count,
        "start_line": 1,
        "end_line": line_count,
        "truncated": False,
        "binary": False,
        "spilled_path": None,
    }


async def read_pdf_bytes(
    root: Path | None,
    rel: str,
    raw: bytes,
    context: ToolContext,
    opts: MediaReadOptions,
) -> JsonObject | str:
    """Extract PDF text (with local OCR/vision fallback for scanned pages) and slice by lines."""
    try:
        extracted = await file_words(raw, file_text.PDF, context, pages=opts.pages, tool="CodeRead")
    except ValueError as err:
        return tool_error(f"Could not read PDF {rel}: {err}")
    sliced = await asyncio.to_thread(
        code_local_exec.format_text_slice,
        root,
        rel,
        extracted.text,
        start_line=opts.start_line,
        limit=opts.limit,
    )
    result: JsonObject = {**sliced, "kind": "pdf"}
    if extracted.outline:
        result["outline"] = extracted.outline
    if extracted.said:
        result["message"] = f"Read {rel}.{extracted.said}"
    return result


async def read_local_code_file(
    workspace_root: str,
    path: str,
    opts: MediaReadOptions,
    context: ToolContext,
) -> JsonObject | str:
    """Read a local workspace file: UTF-8 text, vision-inspected image, or extracted PDF."""
    kind = code_local_exec.classify_read_kind(path)
    try:
        if kind in ("image", "pdf"):
            root, rel, raw = await asyncio.to_thread(
                code_local_exec.read_workspace_bytes,
                workspace_root,
                path,
            )
            if kind == "image":
                return await read_image_bytes(rel, raw, context, question=opts.question)
            return await read_pdf_bytes(root, rel, raw, context, opts)
        return await asyncio.to_thread(
            code_local_exec.read_file,
            workspace_root,
            path,
            start_line=opts.start_line,
            limit=opts.limit,
        )
    except (
        WorkspaceBoundaryError,
        FileNotFoundError,
        IsADirectoryError,
        ValueError,
        OSError,
    ) as err:
        return tool_error(str(err))


async def maybe_decode_remote_media(
    result: JsonObject,
    path: str,
    opts: MediaReadOptions,
    context: ToolContext,
) -> JsonObject | str:
    """Decode remote `code.read` image/PDF data URIs through Atlas's vision/PDF pipeline."""
    if result.get("binary") is not True:
        return result
    decoded = decode_media_data_uri(result.get("content"))
    if decoded is None:
        return result
    mime, raw = decoded
    rel = str(result.get("path") or path)
    max_bytes = code_local_exec.effective_media_limit()
    if len(raw) > max_bytes:
        return tool_error(
            f"File exceeds the safe read limit ({len(raw):,} bytes > {max_bytes:,} bytes): {rel}"
        )
    if mime.startswith("image/"):
        return await read_image_bytes(rel, raw, context, question=opts.question)
    return await read_pdf_bytes(None, rel, raw, context, opts)
