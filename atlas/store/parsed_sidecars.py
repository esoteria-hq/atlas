"""Hash-keyed plain-text document sidecars and `parse-manifest.json` under `parsed_docs_dir()`.

Pure storage layer: takes serialized extraction metadata and page-marked plain text from callers
above `atlas.store`, writes them atomically with 0600 permissions, and serves fast regex grep by
page number.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import time
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, cast

from atlas import paths
from atlas.folder_delete import delete_folder
from atlas.store.forgetting import Phase, Step

MANIFEST_NAME = "parse-manifest.json"
MAX_MANIFEST_ENTRIES = 500
_PAGE_MARKER = re.compile(r"^\[Page (\d+)\]$")


@dataclass(frozen=True)
class SidecarWrite:
    """Inputs for persisting one parsed document sidecar."""

    content: bytes
    media_type: str
    version: str
    rendered_text: str
    payload_json: str
    page_count: int = 0
    scanned_pages: tuple[int, ...] = ()
    status: Literal["complete", "incomplete", "failed"] = "complete"
    outline_preview: str = ""
    name: str = ""
    now: float | None = None


@dataclass(frozen=True)
class StoredSidecar:
    """A cached parsed document on disk alongside its serialized extraction JSON."""

    payload_json: str
    text_path: Path
    manifest_path: Path
    digest: str
    cached: bool


@dataclass(frozen=True)
class SidecarHit:
    """One regex match inside a parsed document sidecar."""

    digest: str
    name: str
    page: int | None
    line_number: int
    line: str


def _sidecar_digest(content: bytes, kind: str, version: str) -> str:
    """Stable content digest keying both the plain-text sidecar and extraction metadata."""
    hasher = hashlib.sha256()
    hasher.update(version.encode("utf-8"))
    hasher.update(b"\0")
    hasher.update(kind.encode("utf-8"))
    hasher.update(b"\0")
    hasher.update(content)
    return hasher.hexdigest()[:32]


def render_page_marked_text(pages: Sequence[str], fallback_text: str) -> str:
    """Render pages as plain text with `[Page N]` markers so line-oriented grep identifies the
    exact page."""
    if pages:
        blocks = [
            f"[Page {number}]\n{page.strip()}"
            for number, page in enumerate(pages, 1)
            if page.strip()
        ]
        if blocks:
            return "\n\n".join(blocks)
    return fallback_text


def load(
    content: bytes, kind: str, version: str, *, home: Path | None = None
) -> StoredSidecar | None:
    """Load a cached sidecar payload and text path if present; None on miss or read error."""
    digest = _sidecar_digest(content, kind, version)
    folder = paths.parsed_docs_dir(home)
    text_path = folder / f"{digest}.txt"
    meta_path = folder / f"{digest}.meta.json"
    if not text_path.is_file() or not meta_path.is_file():
        return None
    try:
        payload_json = meta_path.read_text(encoding="utf-8")
    except OSError:
        return None
    return StoredSidecar(
        payload_json=payload_json,
        text_path=text_path,
        manifest_path=folder / MANIFEST_NAME,
        digest=digest,
        cached=True,
    )


def save(entry: SidecarWrite, *, home: Path | None = None) -> StoredSidecar:
    """Persist page-marked plain text, metadata JSON, and manifest entry atomically."""
    digest = _sidecar_digest(entry.content, entry.media_type, entry.version)
    folder = paths.parsed_docs_dir(home)
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    text_file = f"{digest}.txt"
    text_path = folder / text_file
    meta_path = folder / f"{digest}.meta.json"
    manifest_path = folder / MANIFEST_NAME

    _write_atomic_private(text_path, entry.rendered_text)
    _write_atomic_private(meta_path, entry.payload_json)

    manifest = read_manifest(home=home)
    timestamp = (
        entry.now if entry.now is not None else time.time()  # noqa: TID251 - cache mtime fallback
    )
    manifest[digest] = {
        "name": entry.name,
        "kind": entry.media_type,
        "version": entry.version,
        "text_file": text_file,
        "char_count": len(entry.rendered_text),
        "page_count": entry.page_count,
        "scanned_pages": list(entry.scanned_pages),
        "status": entry.status,
        "outline_preview": entry.outline_preview[:400],
        "updated_at": timestamp,
    }
    if len(manifest) > MAX_MANIFEST_ENTRIES:
        ordered = sorted(
            manifest.items(), key=lambda pair: float(pair[1].get("updated_at", 0.0)), reverse=True
        )
        manifest = dict(ordered[:MAX_MANIFEST_ENTRIES])
    _write_atomic_private(manifest_path, json.dumps(manifest, ensure_ascii=False, indent=2))
    return StoredSidecar(
        payload_json=entry.payload_json,
        text_path=text_path,
        manifest_path=manifest_path,
        digest=digest,
        cached=False,
    )


def read_manifest(*, home: Path | None = None) -> dict[str, dict[str, Any]]:
    """Return the parsed document manifest mapping `digest -> entry`, or `{}` when absent."""
    manifest_path = paths.parsed_docs_dir(home) / MANIFEST_NAME
    if not manifest_path.is_file():
        return {}
    try:
        loaded: object = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(loaded, dict):
        return {}
    return cast(dict[str, dict[str, Any]], loaded)


def search_sidecars(
    pattern: str,
    *,
    digests: Sequence[str] | None = None,
    max_hits: int = 50,
    home: Path | None = None,
) -> list[SidecarHit]:
    """Search parsed plain-text sidecars by case-insensitive regex and return matching lines with
    their `[Page N]` number."""
    compiled = re.compile(pattern, re.IGNORECASE)
    manifest = read_manifest(home=home)
    folder = paths.parsed_docs_dir(home)
    selected = list(digests) if digests is not None else list(manifest.keys())
    hits: list[SidecarHit] = []
    for digest in selected:
        entry = manifest.get(digest)
        if not entry:
            continue
        text_file = entry.get("text_file")
        if not isinstance(text_file, str):
            continue
        path = folder / text_file
        if not path.is_file():
            continue
        name = str(entry.get("name", ""))
        current_page: int | None = None
        try:
            content = path.read_text(encoding="utf-8")
        except OSError:
            continue
        for line_number, line in enumerate(content.splitlines(), 1):
            marker = _PAGE_MARKER.match(line.strip())
            if marker:
                current_page = int(marker.group(1))
                continue
            if compiled.search(line):
                hits.append(
                    SidecarHit(
                        digest=digest,
                        name=name,
                        page=current_page,
                        line_number=line_number,
                        line=line.strip(),
                    )
                )
                if len(hits) >= max_hits:
                    return hits
    return hits


def forget_all(*, home: Path | None = None) -> None:
    """Remove every cached document sidecar and manifest under `paths.parsed_docs_dir(home)`."""
    delete_folder(paths.parsed_docs_dir(home))


FORGETTING = (Step("parsed document sidecars", Phase.AFTER_THE_SESSIONS, lambda _: forget_all()),)


def _write_atomic_private(path: Path, text: str) -> None:
    tmp = path.parent / f".{path.name}.{os.getpid()}.{secrets.token_hex(8)}.tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
        os.replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
