"""Durable user-managed references: links, uploaded files, and pasted text kept verbatim under
What Atlas knows."""

from __future__ import annotations

import json
import os
import re
import sqlite3
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Literal, cast
from urllib.parse import urlsplit

from atlas import paths
from atlas.folder_delete import delete_folder
from atlas.pci_scrub import scrub_pci
from atlas.store.db import transaction
from atlas.store.forgetting import Forgetting, Phase, Step

type ReferenceKind = Literal["link", "file", "text"]

MAX_REFERENCE_FILE_BYTES = 5 * 1024 * 1024
MAX_REFERENCE_TEXT_CHARS = 200_000
MAX_TOPICS_PROMPT = 30
_MAX_TITLE_CHARS = 200
_MAX_NOTE_CHARS = 1000
_MAX_TOPICS_PER_ITEM = 12
_MAX_TOPIC_CHARS = 60
_MAX_FILENAME_CHARS = 120
_MAX_PREVIEW_CHARS = 240
_SAFE_NAME = re.compile(r"[^A-Za-z0-9._ -]+")
_COLUMNS = (
    "id, kind, title, url, content, note, topics_json, "
    "file_name, file_relpath, bytes, created_at, updated_at"
)


@dataclass(frozen=True)
class ReferenceItem:
    id: str
    kind: ReferenceKind
    title: str
    url: str | None
    content: str | None
    note: str
    topics: tuple[str, ...]
    file_name: str | None
    file_relpath: str | None
    bytes: int
    created_at: float
    updated_at: float


@dataclass(frozen=True)
class NewReference:
    kind: ReferenceKind
    title: str
    url: str | None = None
    content: str | None = None
    file_name: str | None = None
    file_bytes: bytes | None = None
    note: str = ""
    topics: Sequence[str] = ()


@dataclass(frozen=True)
class ReferenceContent:
    content: str | None
    is_binary: bool
    path: Path | None
    summary: str


def list_references(
    database: sqlite3.Connection, *, query: str | None = None
) -> list[ReferenceItem]:
    """Every saved reference, newest first, optionally filtered across title, note, topics, url,
    and file name."""
    rows = database.execute(
        f"SELECT {_COLUMNS} FROM user_references ORDER BY updated_at DESC, created_at DESC, id DESC"
    ).fetchall()
    items = [_row_to_item(row) for row in rows]
    needle = (query or "").strip().casefold()
    if not needle:
        return items
    terms = needle.split()
    return [item for item in items if _matches(item, terms)]


def find_reference(database: sqlite3.Connection, ref_id: str) -> ReferenceItem | None:
    """One saved reference by id, or None when absent."""
    row = database.execute(
        f"SELECT {_COLUMNS} FROM user_references WHERE id = ?",
        (ref_id,),
    ).fetchone()
    return _row_to_item(row) if row is not None else None


def add_reference(
    database: sqlite3.Connection,
    entry: NewReference,
    *,
    now: float,
) -> ReferenceItem:
    """Validate and save one link, text, or uploaded file. Raises ValueError on bad input."""
    if entry.kind not in ("link", "file", "text"):
        raise ValueError("Reference kind must be 'link', 'file', or 'text'.")
    clean_title = scrub_pci(_clean_title(entry.title))
    clean_note = scrub_pci(_clean_note(entry.note))
    clean_topics = tuple(scrub_pci(topic) for topic in _clean_topics(entry.topics))
    ref_id = f"ref_{uuid.uuid4().hex[:12]}"

    stored_url: str | None = None
    stored_content: str | None = None
    stored_name: str | None = None
    stored_relpath: str | None = None
    byte_count = 0
    written_path: Path | None = None

    if entry.kind == "link":
        stored_url = _validate_url(entry.url)
    elif entry.kind == "text":
        raw_content, _ = _validate_text(entry.content)
        stored_content = scrub_pci(raw_content)
        byte_count = len(stored_content.encode("utf-8"))
    else:
        stored_name, stored_relpath, byte_count, written_path = _write_file(
            ref_id, entry.file_name, entry.file_bytes
        )

    item = ReferenceItem(
        id=ref_id,
        kind=entry.kind,
        title=clean_title,
        url=stored_url,
        content=stored_content,
        note=clean_note,
        topics=clean_topics,
        file_name=stored_name,
        file_relpath=stored_relpath,
        bytes=byte_count,
        created_at=now,
        updated_at=now,
    )
    try:
        with transaction(database):
            database.execute(
                f"INSERT INTO user_references ({_COLUMNS}) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    item.id,
                    item.kind,
                    item.title,
                    item.url,
                    item.content,
                    item.note,
                    json.dumps(list(item.topics), ensure_ascii=False),
                    item.file_name,
                    item.file_relpath,
                    item.bytes,
                    item.created_at,
                    item.updated_at,
                ),
            )
    except BaseException:
        if written_path is not None:
            written_path.unlink(missing_ok=True)
        raise
    return item


def remove_reference(database: sqlite3.Connection, ref_id: str) -> bool:
    """Remove one reference row and any stored file on disk; returns whether a row was removed."""
    item = find_reference(database, ref_id)
    if item is None:
        return False
    with transaction(database):
        cursor = database.execute("DELETE FROM user_references WHERE id = ?", (ref_id,))
        removed = cursor.rowcount > 0
    if removed and item.file_relpath:
        path = _reference_file_path(item)
        if path is not None:
            path.unlink(missing_ok=True)
    return removed


def _reference_file_path(item: ReferenceItem) -> Path | None:
    """Resolved path under references_dir for an uploaded file, with traversal protection."""
    if not item.file_relpath:
        return None
    base = paths.references_dir().resolve()
    rel = Path(item.file_relpath)
    if rel.is_absolute() or ".." in rel.parts or len(rel.parts) != 1:
        raise ValueError("Reference file path escapes the references folder.")
    candidate = (base / rel).resolve()
    if not candidate.is_relative_to(base):
        raise ValueError("Reference file path escapes the references folder.")
    return candidate


def read_reference_content(item: ReferenceItem) -> ReferenceContent:
    """Read one reference's full payload: URL metadata for link, verbatim text for text, or
    decoded UTF-8 text / binary metadata for file."""
    if item.kind == "link":
        url = item.url or ""
        return ReferenceContent(content=url, is_binary=False, path=None, summary=f"URL: {url}")
    if item.kind == "text":
        text = item.content or ""
        return ReferenceContent(content=text, is_binary=False, path=None, summary=text)
    path = _reference_file_path(item)
    if path is None or not path.is_file():
        return ReferenceContent(
            content=None,
            is_binary=False,
            path=path,
            summary="Stored reference file is missing from disk.",
        )
    data = path.read_bytes()
    if b"\x00" not in data:
        try:
            decoded = data.decode("utf-8")
        except UnicodeDecodeError:
            decoded = None
        if decoded is not None:
            return ReferenceContent(content=decoded, is_binary=False, path=path, summary=decoded)
    name = item.file_name or path.name
    return ReferenceContent(
        content=None,
        is_binary=True,
        path=path,
        summary=f"Binary file '{name}' ({len(data)} bytes) at {path}.",
    )


def preview_of(item: ReferenceItem) -> str | None:
    """Short single-line preview for list views."""
    if item.kind == "link":
        return item.url
    if item.kind == "text" and item.content:
        single = " ".join(item.content.split())
        if len(single) <= _MAX_PREVIEW_CHARS:
            return single
        return single[: _MAX_PREVIEW_CHARS - 3].rstrip() + "..."
    if item.kind == "file":
        return item.file_name
    return None


def prompt_topics(database: sqlite3.Connection) -> tuple[str, ...]:
    """Deduplicated recent topics across all saved references, capped at MAX_TOPICS_PROMPT."""
    rows = database.execute(
        "SELECT title, topics_json FROM user_references "
        "ORDER BY updated_at DESC, created_at DESC, id DESC"
    ).fetchall()
    seen: set[str] = set()
    collected: list[str] = []
    for title, topics_json in rows:
        entries = _decode_topics(topics_json) or ((str(title).strip(),) if title else ())
        for topic in entries:
            key = topic.casefold()
            if key in seen or not topic:
                continue
            seen.add(key)
            collected.append(topic)
            if len(collected) >= MAX_TOPICS_PROMPT:
                return tuple(collected)
    return tuple(collected)


def _forget_all(forgetting: Forgetting) -> None:
    with transaction(forgetting.database):
        forgetting.database.execute("DELETE FROM user_references")
    delete_folder(paths.references_dir())


FORGETTING = (Step("references", Phase.AFTER_THE_SESSIONS, _forget_all),)


def _matches(item: ReferenceItem, terms: list[str]) -> bool:
    haystack = " ".join(
        [
            item.title,
            item.note,
            *item.topics,
            item.url or "",
            item.file_name or "",
        ]
    ).casefold()
    return all(term in haystack for term in terms)


def _clean_title(raw: str) -> str:
    cleaned = " ".join(raw.split())
    if not cleaned:
        raise ValueError("Title is required.")
    if len(cleaned) > _MAX_TITLE_CHARS:
        raise ValueError(f"Title must be at most {_MAX_TITLE_CHARS} characters.")
    return cleaned


def _clean_note(raw: str) -> str:
    cleaned = raw.strip()
    if len(cleaned) > _MAX_NOTE_CHARS:
        raise ValueError(f"Note must be at most {_MAX_NOTE_CHARS} characters.")
    return cleaned


def _clean_topics(raw: Sequence[str]) -> tuple[str, ...]:
    seen: set[str] = set()
    cleaned: list[str] = []
    for entry in raw:
        topic = " ".join(entry.split())
        if not topic:
            continue
        if len(topic) > _MAX_TOPIC_CHARS:
            topic = topic[:_MAX_TOPIC_CHARS].rstrip()
        key = topic.casefold()
        if key in seen:
            continue
        seen.add(key)
        cleaned.append(topic)
        if len(cleaned) >= _MAX_TOPICS_PER_ITEM:
            break
    return tuple(cleaned)


def _validate_url(raw: str | None) -> str:
    cleaned = (raw or "").strip()
    if not cleaned:
        raise ValueError("URL is required for a link reference.")
    if any(ch.isspace() for ch in cleaned):
        raise ValueError("URL must not contain spaces.")
    parsed = urlsplit(cleaned)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError("URL must start with http:// or https:// and include a host.")
    return cleaned


def _validate_text(raw: str | None) -> tuple[str, int]:
    if raw is None or not raw.strip():
        raise ValueError("Text content is required for a text reference.")
    if len(raw) > MAX_REFERENCE_TEXT_CHARS:
        raise ValueError(f"Text reference exceeds {MAX_REFERENCE_TEXT_CHARS} characters.")
    return raw, len(raw.encode("utf-8"))


def _sanitize_filename(raw: str | None) -> str:
    name = (raw or "").strip()
    name = PureWindowsPath(PurePosixPath(name).name).name
    name = _SAFE_NAME.sub("_", name).strip(" .")
    if not name or name in (".", ".."):
        name = "reference"
    if len(name) > _MAX_FILENAME_CHARS:
        stem, dot, ext = name.rpartition(".")
        if dot and stem and len(ext) <= 16:
            keep = _MAX_FILENAME_CHARS - len(ext) - 1
            name = f"{stem[:keep]}.{ext}"
        else:
            name = name[:_MAX_FILENAME_CHARS]
    return name


def _write_file(
    ref_id: str, file_name: str | None, file_bytes: bytes | None
) -> tuple[str, str, int, Path]:
    if file_bytes is None or len(file_bytes) == 0:
        raise ValueError("File bytes are required for an uploaded file.")
    if len(file_bytes) > MAX_REFERENCE_FILE_BYTES:
        raise ValueError("File exceeds the 5 MB reference limit.")
    safe_name = _sanitize_filename(file_name)
    relpath = f"{ref_id}_{safe_name}"
    folder = paths.references_dir()
    folder.mkdir(parents=True, exist_ok=True)
    os.chmod(folder, 0o700)
    base = folder.resolve()
    dest = (base / relpath).resolve()
    if not dest.is_relative_to(base):
        raise ValueError("Reference file path escapes the references folder.")
    staged = base / f".{ref_id}.{uuid.uuid4().hex[:8]}.tmp"
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    fd = os.open(staged, flags, 0o600)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(file_bytes)
        os.chmod(staged, 0o600)
        os.replace(staged, dest)
        os.chmod(dest, 0o600)
    except BaseException:
        staged.unlink(missing_ok=True)
        raise
    return safe_name, relpath, len(file_bytes), dest


def _decode_topics(raw: object) -> tuple[str, ...]:
    if not isinstance(raw, str):
        return ()
    try:
        parsed: object = json.loads(raw)
    except ValueError:
        return ()
    if not isinstance(parsed, list):
        return ()
    return tuple(str(entry) for entry in cast(list[object], parsed) if isinstance(entry, str))


def _row_to_item(row: tuple[object, ...]) -> ReferenceItem:
    return ReferenceItem(
        id=str(row[0]),
        kind=cast(ReferenceKind, str(row[1])),
        title=str(row[2]),
        url=str(row[3]) if row[3] is not None else None,
        content=str(row[4]) if row[4] is not None else None,
        note=str(row[5] or ""),
        topics=_decode_topics(row[6]),
        file_name=str(row[7]) if row[7] is not None else None,
        file_relpath=str(row[8]) if row[8] is not None else None,
        bytes=int(cast(int, row[9] or 0)),
        created_at=float(cast(float, row[10])),
        updated_at=float(cast(float, row[11])),
    )
