"""Pure payload helpers for Auto Review: media/base64 blob summarization, binary MIME sniffing,
and chunking long lists of short items."""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
import mimetypes
import posixpath
import re
from dataclasses import dataclass
from typing import Any, cast

_DATA_URI_RE = re.compile(
    r"^data:(?P<mime>[a-zA-Z0-9.+_-]+/[a-zA-Z0-9.+_-]+);base64,(?P<data>[A-Za-z0-9+/=\s]+)$"
)
_RAW_B64_RE = re.compile(r"^[A-Za-z0-9+/=\r\n]+$")

_MIN_DATA_URI_B64_CHARS = 512
_MIN_RAW_B64_CHARS = 1024
_DEFAULT_CHUNK_SIZE = 10
_MAX_SHORT_ITEM_CHARS = 512
_MAX_CHUNKABLE_ITEMS = 500

_OFFICE_EXTENSIONS: dict[str, str] = {
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
}

_SAFE_MEDIA_EXTENSIONS: dict[str, frozenset[str]] = {
    "image/png": frozenset({".png"}),
    "image/jpeg": frozenset({".jpg", ".jpeg"}),
    "image/gif": frozenset({".gif"}),
    "image/webp": frozenset({".webp"}),
    "application/pdf": frozenset({".pdf"}),
    "audio/mpeg": frozenset({".mp3"}),
    "audio/wav": frozenset({".wav"}),
    "video/mp4": frozenset({".mp4", ".m4v"}),
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": frozenset({".docx"}),
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": frozenset({".xlsx"}),
    "application/vnd.openxmlformats-officedocument.presentationml.presentation": frozenset(
        {".pptx"}
    ),
}

_EXECUTABLE_MAGICS = (
    b"\x7fELF",
    b"MZ",
    b"\xfe\xed\xfa\xce",
    b"\xfe\xed\xfa\xcf",
    b"\xcf\xfa\xed\xfe",
)
_MAGIC_PREFIXES: tuple[tuple[bytes, str], ...] = (
    (b"\x89PNG\r\n\x1a\n", "image/png"),
    (b"\xff\xd8\xff", "image/jpeg"),
    (b"GIF87a", "image/gif"),
    (b"GIF89a", "image/gif"),
    (b"%PDF-", "application/pdf"),
    (b"ID3", "audio/mpeg"),
    (b"\xff\xfb", "audio/mpeg"),
)
_RIFF_KINDS: dict[bytes, str] = {b"WEBP": "image/webp", b"WAVE": "audio/wav"}


@dataclass(frozen=True)
class ChunkSlice:
    """One slice of a long list argument reviewed independently by Auto Review."""

    field: str
    index: int
    total: int
    start: int
    end: int
    total_items: int
    arguments: dict[str, Any]


def human_size(num_bytes: int) -> str:
    """Compact human-readable byte size for Auto Review summaries and card metadata."""
    if num_bytes < 1024:
        return f"{num_bytes} B"
    if num_bytes < 1024 * 1024:
        return f"{num_bytes / 1024:.1f} KB"
    return f"{num_bytes / (1024 * 1024):.1f} MB"


def _sniff_magic(raw: bytes, ext: str) -> str | None:
    if raw.startswith(_EXECUTABLE_MAGICS):
        return "application/x-executable"
    if raw.startswith(b"PK\x03\x04"):
        return _OFFICE_EXTENSIONS.get(ext, "application/zip")
    if len(raw) >= 12 and raw[:4] == b"RIFF" and raw[8:12] in _RIFF_KINDS:
        return _RIFF_KINDS[raw[8:12]]
    if len(raw) >= 12 and raw[4:8] == b"ftyp":
        return "video/mp4"
    return next((mime for prefix, mime in _MAGIC_PREFIXES if raw.startswith(prefix)), None)


def sniff_media_type(raw: bytes, path: str | None = None) -> str:
    """Detect a binary payload's MIME type from magic bytes first, then filename extension."""
    ext = posixpath.splitext(path.strip().lower())[1] if path else ""
    if (magic := _sniff_magic(raw, ext)) is not None:
        return magic
    if path and (guessed := mimetypes.guess_type(path)[0]):
        return guessed
    return "application/octet-stream"


def is_safe_binary_write(path: str, raw: bytes, media_type: str) -> bool:
    """Whether a binary file write is a known non-executable media/document format whose extension
    matches its detected magic bytes (safe for Auto Review LLM evaluation instead of hard floor)."""
    if raw.startswith(_EXECUTABLE_MAGICS):
        return False
    allowed_exts = _SAFE_MEDIA_EXTENSIONS.get(media_type)
    if not allowed_exts:
        return False
    ext = posixpath.splitext(path.strip().lower())[1]
    if ext not in allowed_exts:
        return False
    # Require magic-byte confirmation so an arbitrary binary cannot spoof a safe extension.
    return sniff_media_type(raw, path=None) in (media_type, "application/zip")


def summarize_blobs(value: Any) -> Any:
    """Recursively replace large base64/media blobs in tool arguments with compact metadata
    summaries (`[base64 omitted: <mime>, <size>, sha256:<prefix>]`) while preserving all text."""
    if isinstance(value, str):
        return _summarize_string(value)
    if isinstance(value, list):
        items = cast(list[object], value)
        return [summarize_blobs(item) for item in items]
    if isinstance(value, dict):
        mapping = cast(dict[object, object], value)
        return {key: summarize_blobs(item) for key, item in mapping.items()}
    return value


def _summarize_string(text: str) -> str:
    stripped = text.strip()
    if len(stripped) < _MIN_DATA_URI_B64_CHARS:
        return text
    if stripped.startswith("data:") and ";base64," in stripped[:128]:
        matched = _DATA_URI_RE.match(stripped)
        if matched is not None:
            mime = matched.group("mime").lower()
            raw = _decode_base64(matched.group("data"))
            if raw is not None:
                return _placeholder(mime, raw)
            raw_fallback = matched.group("data").encode("utf-8", errors="ignore")
            return _placeholder(mime, raw_fallback)
    if len(stripped) >= _MIN_RAW_B64_CHARS and _RAW_B64_RE.match(stripped):
        raw = _decode_base64(stripped)
        if raw is not None and _looks_like_binary_bytes(raw):
            mime = sniff_media_type(raw)
            return _placeholder(mime, raw)
    return text


def _decode_base64(encoded: str) -> bytes | None:
    compact = "".join(encoded.split())
    if len(compact) < 64 or len(compact) % 4 != 0:
        return None
    try:
        return base64.b64decode(compact, validate=True)
    except (binascii.Error, ValueError):
        return None


def _looks_like_binary_bytes(raw: bytes) -> bool:
    if not raw:
        return False
    if sniff_media_type(raw) != "application/octet-stream":
        return True
    sample = raw[:4096]
    if b"\x00" in sample:
        return True
    non_printable = sum(1 for b in sample if b < 9 or (13 < b < 32) or b > 126)
    return non_printable / len(sample) > 0.15


def _placeholder(mime: str, raw: bytes) -> str:
    digest = hashlib.sha256(raw).hexdigest()[:12]
    return f"[base64 omitted: {mime}, {human_size(len(raw))}, sha256:{digest}]"


def split_list_chunks(
    arguments: dict[str, Any], *, chunk_size: int = _DEFAULT_CHUNK_SIZE
) -> list[ChunkSlice]:
    """Split a tool call carrying one dominant long list of short items into bounded chunks.
    Returns an empty list when the call does not need chunked review."""
    if chunk_size < 1:
        return []
    candidates: list[tuple[str, list[object]]] = []
    for key, value in arguments.items():
        if isinstance(value, list):
            items_list = cast(list[object], value)
            if chunk_size < len(items_list) <= _MAX_CHUNKABLE_ITEMS and _all_short_items(
                items_list
            ):
                candidates.append((key, items_list))
    if len(candidates) != 1:
        return []
    field, items = candidates[0]
    total_items = len(items)
    total_chunks = (total_items + chunk_size - 1) // chunk_size
    slices: list[ChunkSlice] = []
    for idx in range(total_chunks):
        start = idx * chunk_size
        end = min(start + chunk_size, total_items)
        chunk_args: dict[str, Any] = {**arguments, field: items[start:end]}
        slices.append(
            ChunkSlice(
                field=field,
                index=idx,
                total=total_chunks,
                start=start,
                end=end,
                total_items=total_items,
                arguments=chunk_args,
            )
        )
    return slices


def _all_short_items(items: list[object]) -> bool:
    for item in items:
        try:
            rendered = json.dumps(item, ensure_ascii=False)
        except (TypeError, ValueError):
            return False
        if len(rendered) > _MAX_SHORT_ITEM_CHARS:
            return False
    return True
