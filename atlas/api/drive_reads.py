"""A published file's Download, preview pages and sheet grid read from its Drive file as it is now
(`connections.drive_reading`), for `artifact.read`, `artifact.preview` and `artifact.sheets`; the
version Atlas made, marked `stale` or `removed`, when it can't be. A read that comes in chunks
takes them all from what its first chunk read (`Views`), so a download never mixes two versions."""

import hashlib
import sqlite3
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Literal, Protocol

from atlas.api import file_reads
from atlas.api.background_loops import BackgroundLoops
from atlas.api.contracts.artifacts import ArtifactSheetsResult, DriveState
from atlas.connections import drive_reading
from atlas.connections.reach import Using
from atlas.integrations.providers import Providers
from atlas.store.drive_files import DriveFile
from atlas.store.published_files import PublishedFile

type Form = Literal["office", "pages"]
# The most chunked reads one socket keeps open at once; an abandoned one gives way to a new one.
_MOST_OPEN = 4


@dataclass(frozen=True)
class Read:
    """What a chunked read serves: the content, its digest, how its Drive file was read, and, for
    a download, the name it saves as."""

    content: bytes
    digest: str
    drive_state: DriveState | None
    name: str | None = None


class Views:
    """The content each chunked read on a socket began with, by file and form: read again at the
    first chunk, dropped after the last."""

    def __init__(self) -> None:
        self._open: dict[tuple[str, Form], Read] = {}

    async def chunk(
        self, file_id: str, form: Form, offset: int, read: Callable[[], Awaitable[Read]]
    ) -> Read:
        key = (file_id, form)
        if offset == 0 or key not in self._open:
            self._open.pop(key, None)
            while len(self._open) >= _MOST_OPEN:
                self._open.pop(next(iter(self._open)))
            self._open[key] = await read()
        return self._open[key]

    def done(self, file_id: str, form: Form) -> None:
        self._open.pop((file_id, form), None)


class _Accounts(Protocol):
    @property
    def providers(self) -> Providers: ...
    @property
    def clock(self) -> Callable[[], datetime]: ...


class Reading(Protocol):
    @property
    def database(self) -> sqlite3.Connection: ...
    @property
    def accounts(self) -> _Accounts: ...
    @property
    def views(self) -> Views: ...
    @property
    def loops(self) -> BackgroundLoops: ...


def using(connection: Reading) -> Using:
    return Using(connection.database, connection.accounts.providers, connection.accounts.clock)


async def office(connection: Reading, file: PublishedFile) -> Read:
    """The file as Download takes it (`drive_reading.office_file`)."""
    version = await drive_reading.office_file(using(connection), file)
    return Read(version.content, _digest(version.content), version.state, version.name)


async def pages(
    connection: Reading, placed: DriveFile, kept: Callable[[], Awaitable[tuple[bytes, str]]]
) -> Read:
    """The PDF of `placed`'s pages as it is now, else `kept()`, the PDF Atlas made of its
    version, and its digest. Raises what `kept` raises."""
    try:
        content = await drive_reading.pages_now(using(connection), placed)
    except drive_reading.Unread as unread:
        content, digest = await kept()
        return Read(content, digest, unread.state)
    return Read(content, _digest(content), "current")


async def sheets(
    connection: Reading,
    file: PublishedFile,
    placed: DriveFile,
    kept: Callable[[], Awaitable[ArtifactSheetsResult]],
) -> ArtifactSheetsResult:
    """The sheets of `placed` as its cells show now, else `kept()`, those of Atlas's version."""
    try:
        found = await drive_reading.sheets_now(using(connection), file, placed)
    except drive_reading.Unread as unread:
        return (await kept()).model_copy(update={"drive_state": unread.state})
    return file_reads.grid(found, "current")


def _digest(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()
