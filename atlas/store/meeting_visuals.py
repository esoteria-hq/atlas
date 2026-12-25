"""Shared-screen visual captures stored beside a meeting recording."""

from __future__ import annotations

import math
import re
import shutil
import sqlite3
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, cast
from uuid import UUID

from atlas import paths
from atlas.store.db import transaction

type VisualMediaType = Literal["image/png", "image/jpeg", "image/webp"]

TAG_PATTERN = re.compile(r"^S[1-9]\d{0,4}$")
MAX_VISUALS_PER_RECORDING = 60
MEDIA_TYPE_EXTENSIONS: dict[VisualMediaType, str] = {
    "image/png": "png",
    "image/jpeg": "jpg",
    "image/webp": "webp",
}


@dataclass(frozen=True)
class MeetingVisual:
    recording_id: str
    tag: str
    at_sec: float
    caption: str
    media_type: VisualMediaType
    sha256: str
    width: int
    height: int
    kept: bool


def validate_tag(tag: str) -> str:
    """Return `tag` when it matches `S1`..`S99999`, otherwise raise ValueError."""
    if not TAG_PATTERN.fullmatch(tag):
        raise ValueError(f"Invalid meeting visual tag: {tag!r}")
    return tag


def validate_media_type(media_type: str) -> VisualMediaType:
    """Return `media_type` when supported for meeting visuals, otherwise raise ValueError."""
    if media_type == "image/png":
        return "image/png"
    if media_type == "image/jpeg":
        return "image/jpeg"
    if media_type == "image/webp":
        return "image/webp"
    raise ValueError(f"Unsupported meeting visual media type: {media_type!r}")


def visual_path(recording_id: str, tag: str, media_type: str) -> Path:
    """Safe path on disk for a recording's captured visual frame."""
    canonical_id = str(UUID(recording_id))
    valid_tag = validate_tag(tag)
    valid_media = validate_media_type(media_type)
    folder = paths.recordings_dir() / canonical_id
    return folder / f"{valid_tag}.{MEDIA_TYPE_EXTENSIONS[valid_media]}"


def save(database: sqlite3.Connection, visual: MeetingVisual, *, now: float) -> MeetingVisual:
    """Insert or replace one captured visual's metadata."""
    canonical_id = str(UUID(visual.recording_id))
    valid_tag = validate_tag(visual.tag)
    valid_media = validate_media_type(visual.media_type)
    if not math.isfinite(visual.at_sec) or visual.at_sec < 0:
        raise ValueError("Meeting visual timestamp must be non-negative and finite.")
    if visual.width < 0 or visual.height < 0:
        raise ValueError("Meeting visual dimensions must be non-negative.")
    saved = MeetingVisual(
        recording_id=canonical_id,
        tag=valid_tag,
        at_sec=float(visual.at_sec),
        caption=visual.caption,
        media_type=valid_media,
        sha256=visual.sha256,
        width=int(visual.width),
        height=int(visual.height),
        kept=bool(visual.kept),
    )
    with transaction(database):
        database.execute(
            "INSERT INTO meeting_visuals"
            " (recording_id, tag, at_sec, caption, media_type, sha256, width, height, kept,"
            " created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
            " ON CONFLICT (recording_id, tag) DO UPDATE SET"
            " at_sec = excluded.at_sec, caption = excluded.caption,"
            " media_type = excluded.media_type, sha256 = excluded.sha256,"
            " width = excluded.width, height = excluded.height,"
            " kept = excluded.kept, created_at = excluded.created_at",
            (
                saved.recording_id,
                saved.tag,
                saved.at_sec,
                saved.caption,
                saved.media_type,
                saved.sha256,
                saved.width,
                saved.height,
                int(saved.kept),
                now,
            ),
        )
    return saved


def count_of(database: sqlite3.Connection, recording_id: str) -> int:
    """Number of captured visuals currently stored for `recording_id`."""
    row = database.execute(
        "SELECT COUNT(*) FROM meeting_visuals WHERE recording_id = ?",
        (recording_id,),
    ).fetchone()
    return int(row[0]) if row else 0


def of_recording(
    database: sqlite3.Connection, recording_id: str, *, kept_only: bool = False
) -> list[MeetingVisual]:
    """Captured visuals for `recording_id`, ordered by timestamp then tag."""
    if kept_only:
        rows = database.execute(
            "SELECT recording_id, tag, at_sec, caption, media_type, sha256, width, height, kept"
            " FROM meeting_visuals WHERE recording_id = ? AND kept = 1"
            " ORDER BY at_sec ASC, tag ASC",
            (recording_id,),
        ).fetchall()
    else:
        rows = database.execute(
            "SELECT recording_id, tag, at_sec, caption, media_type, sha256, width, height, kept"
            " FROM meeting_visuals WHERE recording_id = ?"
            " ORDER BY at_sec ASC, tag ASC",
            (recording_id,),
        ).fetchall()
    return [_from_row(row) for row in rows]


def get(database: sqlite3.Connection, recording_id: str, tag: str) -> MeetingVisual | None:
    """One captured visual by recording id and tag, or None if absent."""
    row = database.execute(
        "SELECT recording_id, tag, at_sec, caption, media_type, sha256, width, height, kept"
        " FROM meeting_visuals WHERE recording_id = ? AND tag = ?",
        (recording_id, tag),
    ).fetchone()
    return _from_row(row) if row else None


def mark_kept(
    database: sqlite3.Connection, recording_id: str, kept_captions: Mapping[str, str]
) -> None:
    """Mark exactly the tags in `kept_captions` as kept for `recording_id` and update captions."""
    with transaction(database):
        database.execute(
            "UPDATE meeting_visuals SET kept = 0 WHERE recording_id = ?",
            (recording_id,),
        )
        for tag, caption in kept_captions.items():
            database.execute(
                "UPDATE meeting_visuals SET kept = 1, caption = ?"
                " WHERE recording_id = ? AND tag = ?",
                (caption, recording_id, tag),
            )


def read_bytes(visual: MeetingVisual) -> bytes | None:
    """Read raw image bytes from disk for `visual`, or None if the file is missing."""
    path = visual_path(visual.recording_id, visual.tag, visual.media_type)
    if not path.is_file():
        return None
    return path.read_bytes()


def delete_files_of(recording_id: str) -> None:
    """Remove all on-disk visual files stored for `recording_id`."""
    folder = paths.recordings_dir() / str(UUID(recording_id))
    shutil.rmtree(folder, ignore_errors=True)


def _from_row(row: tuple[object, ...]) -> MeetingVisual:
    return MeetingVisual(
        recording_id=str(row[0]),
        tag=str(row[1]),
        at_sec=float(cast(float, row[2])),
        caption=str(row[3]),
        media_type=validate_media_type(str(row[4])),
        sha256=str(row[5]),
        width=int(cast(int, row[6])),
        height=int(cast(int, row[7])),
        kept=bool(row[8]),
    )
