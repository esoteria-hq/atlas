"""What a desktop sends the user's own Atlas server for the developer to read (its crash reports,
its log): each kept privately in a folder of the profile's home, named by when it came and the
desktop that sent it, only the newest few kept
(docs/adr/2026-11-02-desktop-crash-reports-go-to-the-users-own-server.md)."""

import asyncio
import os
import re
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from fastapi import HTTPException, Request

from atlas.api.contracts.compatibility import CLIENT_VERSION_HEADER

_VERSION = re.compile(r"\d{1,4}\.\d{1,4}\.\d{1,4}")


@dataclass(frozen=True)
class Kept:
    """Where an upload is kept, how big each may be and how many stay."""

    folder: Path
    # The ending of each kept file's name (".dmp").
    suffix: str
    max_bytes: int
    newest: int
    # What a refused upload is told: one too big, one empty.
    too_big: str
    empty: str
    # What every upload starts with (gzip's magic bytes), and what one that doesn't is told.
    starts: bytes = b""
    not_it: str = ""


async def keep_upload(request: Request, kept: Kept) -> tuple[str, int]:
    """The request's body kept 0600 in `kept.folder` (made 0700, or made so again) as
    `<id><suffix>`, its oldest beyond `kept.newest` deleted; returns the id and its size. Refuses
    one past `max_bytes` (413), empty or not starting as it must (400), keeping nothing."""
    version = request.headers.get(CLIENT_VERSION_HEADER, "")
    # Named by when it came, so the names sort oldest first, and by the desktop that sent it.
    name = "-".join(
        (
            datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ"),  # noqa: TID251 - written before the clock rule
            secrets.token_hex(4),
            version if _VERSION.fullmatch(version) else "unknown",
        )
    )
    kept.folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    # `mkdir` leaves a folder that was already there as open as it was.
    kept.folder.chmod(0o700)
    staged = kept.folder / f"{name}.partial"
    try:
        body = bytearray()
        async for chunk in request.stream():
            body += chunk
            if len(body) > kept.max_bytes:
                raise HTTPException(413, kept.too_big)
        if not body:
            raise HTTPException(400, kept.empty)
        if not body.startswith(kept.starts):
            raise HTTPException(400, kept.not_it)
        await asyncio.to_thread(_write, staged, body)
        os.replace(staged, kept.folder / f"{name}{kept.suffix}")
    finally:
        staged.unlink(missing_ok=True)
    for old in sorted(kept.folder.glob(f"*{kept.suffix}"))[: -kept.newest]:
        old.unlink(missing_ok=True)
    return name, len(body)


def _write(path: Path, body: bytearray) -> None:
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "wb") as file:
        file.write(body)
        file.flush()
        os.fsync(file.fileno())
