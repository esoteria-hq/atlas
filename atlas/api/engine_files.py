"""Files on the computer the engine runs on, answered by the engine itself where no Mac app answers
them (docs/adr/2026-12-03-the-engine-reads-files-itself-where-no-mac-app-does.md): the engine's
own Device, a `Line` attached to `Devices` like a Mac's, so every Files tool and the Rolodex's
readings ask it as they ask a Mac. It answers as a Mac does (`desktop/src/main/mac-files/`):
files.changed by the files' own times, files.scope and files.read here, with Filter 1 and the
off-limits places applied; files.search and files.list in `engine_file_search`. Params and
results are checked against the device line's contracts, as a Mac's answers are.

Its reach is the folders `atlas.devices.local_folders` names, as switched on in config.yaml, for
chat too: where keys and sign-ins are kept is refused however a path gets there, its links
followed first. The work runs off the event loop."""

import asyncio
import base64
import binascii
import json
import os
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ValidationError

from atlas.api.contracts.device import (
    FilesChangedParams,
    FilesChangedResult,
    FilesScopeParams,
    FilesScopeResult,
    MacFile,
)
from atlas.api.contracts.mac_files import FilesReadParams, FilesReadResult
from atlas.api.contracts.registry import DEVICE_METHODS
from atlas.api.engine_file_reach import (
    CHUNK_BYTES,
    Fingerprints,
    Reach,
    Root,
    readable,
    resolve,
)
from atlas.api.engine_file_search import Insides, list_folder, search
from atlas.devices import local_folders
from atlas.devices.devices import JsonObject, Refused
from atlas.devices.local_folders import OffLimits

# A files.changed page holds at most this many files (files.ts's PAGE_FILES).
PAGE_FILES = 50
# Entries files.changed looks at in one folder, at most: past it the folder is said to be
# incomplete, never empty.
MOST_WALKED = 200_000
# A name placed inside a folder to ask whether files there would be in reach (files.ts).
_FOLDER_PROBE = "atlas-scope.txt"


@dataclass(frozen=True)
class _Found:
    """A file Filter 1 lets through, as it is now."""

    real: str
    path: str
    stats: os.stat_result

    @property
    def changed(self) -> float:
        return self.stats.st_mtime


type _Answer = Callable[["EngineFiles", Any], BaseModel]


class EngineFiles:
    """The engine's own Device's line: Files on this computer, for `Devices.attach`."""

    def __init__(
        self, platform: str, home: Path, *, name: str, account_home: Path | None = None
    ) -> None:
        """Files on a computer of `platform` (`sys.platform`, one `local_folders.PLATFORMS`
        names) with `home` its user's home folder and `account_home` the account's own, when
        `home` stands in for it."""
        folders = local_folders.of(platform, home)
        if folders is None:
            raise ValueError(f"The engine reads no folders itself on {platform}.")
        self.platform = platform
        self.folders = folders
        self.home = home
        self.account_home = account_home or home
        self.name = name
        self.fingerprints = Fingerprints()
        self.insides = Insides()

    def files_open(self) -> frozenset[str]:
        """The folders switched on in config.yaml that are on this computer."""
        return frozenset(f.key for f in local_folders.switched_on(self.folders) if f.path.is_dir())

    def reach(self) -> Reach:
        """The folders as they are now, with the off-limits places as they are now: documents
        mounted after the engine started are read too."""
        off_limits = OffLimits.of(self.platform, self.home, account_home=self.account_home)
        on = frozenset(folder.key for folder in local_folders.switched_on(self.folders))
        home = os.path.realpath(self.home)
        roots: list[Root] = []
        for folder in self.folders:
            if not folder.path.is_dir():
                continue
            real = os.path.realpath(folder.path)
            if off_limits(real):
                continue
            under = os.path.relpath(real, home)
            shown = real if under.startswith("..") else f"~/{under}"
            roots.append(Root(folder, real, shown))
        return Reach(home, roots, on, off_limits)

    async def ask(self, method: str, params: JsonObject) -> JsonObject:
        """Answer an ask as a Mac would; raises Refused as a Mac refuses."""
        answer = _ANSWERS.get(method)
        contract = DEVICE_METHODS.get(method)
        if answer is None or contract is None:
            raise Refused("bad_request", f"{self.name} can't do {method}.")
        try:
            asked = contract.params.model_validate(params)
        except ValidationError as error:
            raise Refused("bad_request", f"That ask doesn't fit {method}: {error}") from None
        result = await asyncio.to_thread(answer, self, asked)
        return contract.result.model_validate(result.model_dump()).model_dump()


def changed(files: EngineFiles, params: FilesChangedParams) -> FilesChangedResult:
    """Files changed or arrived in the window, newest changed first, a page at a time."""
    reach = files.reach()
    after = _read_cursor(params.cursor) if params.cursor is not None else None
    incomplete: list[str] = []
    found: list[_Found] = []
    for root in reach.on_roots():
        walked = _walk(reach, root, params.most_bytes)
        found += walked.found
        if not walked.whole:
            incomplete.append(f"{root.shown}/")
    since, before = params.since, params.before
    kept = [
        file
        for file in found
        if (since is None or file.changed >= since or file.stats.st_ctime >= since)
        and (before is None or file.changed < before)
        and (after is None or (-file.changed, file.path) > (-after[0], after[1]))
    ]
    kept.sort(key=lambda file: (-file.changed, file.path))
    page = kept[:PAGE_FILES]
    listed: list[MacFile] = []
    for file in page:
        try:
            fingerprint = files.fingerprints.of(file.real, file.stats)
        except OSError:
            incomplete.append(f"{reach.shown(os.path.dirname(file.real))}/")
            continue
        listed.append(
            MacFile(
                path=file.path,
                size=file.stats.st_size,
                changed=file.changed,
                pages=None,
                fingerprint=fingerprint,
            )
        )
    more = len(kept) > len(page)
    return FilesChangedResult(
        files=listed,
        cursor=_write_cursor(page[-1]) if more else None,
        incomplete_folders=list(dict.fromkeys(incomplete)),
    )


@dataclass(frozen=True)
class _Walked:
    found: list[_Found]
    # Every entry was looked at: not cut off at MOST_WALKED nor kept out of a folder.
    whole: bool


def _walk(reach: Reach, root: Root, most_bytes: int) -> _Walked:
    """The files under `root` Filter 1 lets through, of at most `most_bytes`; links to folders
    aren't followed, a link to a file is taken where it really is."""
    found: list[_Found] = []
    looked = 0
    whole = True

    def unreadable(_: OSError) -> None:
        nonlocal whole
        whole = False

    for folder, folders, names in os.walk(root.real, onerror=unreadable):
        folders[:] = [
            name
            for name in folders
            if not reach.skipped(os.path.join(folder, name))
            and not reach.off_limits(os.path.join(folder, name))
        ]
        for name in names:
            looked += 1
            if looked > MOST_WALKED:
                return _Walked(found, whole=False)
            if not readable(name):
                continue
            file = _look(reach, os.path.join(folder, name), most_bytes)
            if file is not None:
                found.append(file)
    return _Walked(found, whole)


def _look(reach: Reach, path: str, most_bytes: float = float("inf")) -> _Found | None:
    """The file at `path` when Filter 1 lets it through, of at most `most_bytes`; else None."""
    try:
        real = os.path.realpath(path)
        stats = os.stat(real)
    except OSError:
        return None
    if not os.path.isfile(real) or not readable(os.path.basename(real)):
        return None
    if stats.st_size > most_bytes:
        return None
    place = reach.place(real)
    if place[0] != "in_reach":
        return None
    return _Found(real, place[2], stats)


def scope(files: EngineFiles, params: FilesScopeParams) -> FilesScopeResult:
    """Whether a path is in the background reach (Filter 1 in a folder switched on), named as
    files.changed and files.read name it."""
    reach = files.reach()
    path = read_path = params.path
    eligible = present = False
    try:
        real = os.path.realpath(reach.named(params.path), strict=True)
    except (OSError, Refused):
        real = None
    if real is not None and not reach.off_limits(real):
        present = True
        probe = os.path.join(real, _FOLDER_PROBE) if params.folder else real
        kind, _, shown = reach.place(probe)
        if params.folder:
            eligible = kind == "in_reach" and os.path.isdir(real)
        else:
            eligible = (
                kind == "in_reach" and os.path.isfile(real) and readable(os.path.basename(real))
            )
        if kind == "in_reach":
            path = shown[: -len(_FOLDER_PROBE)] if params.folder else shown
            read_path = reach.shown(real) + ("/" if params.folder else "")
    return FilesScopeResult(
        path=path,
        read_path=read_path,
        eligible=eligible,
        present=present,
        reason=None
        if eligible
        else (
            "This path is outside the folders Atlas reads on its own on this computer. Switch its"
            " folder on, choose a file Atlas reads, or ask in chat."
        ),
    )


def read(files: EngineFiles, params: FilesReadParams) -> FilesReadResult:
    """Up to CHUNK_BYTES of a file from `offset`, checked against its fingerprint."""
    reach = files.reach()
    real = resolve(reach, params.path, files.name)
    shown = reach.shown(real)
    if not os.path.isfile(real):
        raise Refused("bad_request", f"{shown} isn't a file.")
    stats = os.stat(real)
    now = files.fingerprints.of(real, stats)
    if params.fingerprint is not None and params.fingerprint != now:
        raise Refused("changed", f"{shown} changed while Atlas read it.")
    if params.offset > stats.st_size:
        raise Refused("bad_request", "That isn't a place in the file.")
    with open(real, "rb") as file:
        file.seek(params.offset)
        chunk = file.read(CHUNK_BYTES)
    return FilesReadResult(
        path=shown,
        data=base64.b64encode(chunk).decode(),
        size=stats.st_size,
        end=params.offset + len(chunk) >= stats.st_size,
        fingerprint=now,
        changed=stats.st_mtime,
    )


def _write_cursor(file: _Found) -> str:
    return base64.urlsafe_b64encode(json.dumps([file.changed, file.path]).encode()).decode()


def _read_cursor(cursor: str) -> tuple[float, str]:
    try:
        changed, path = json.loads(base64.urlsafe_b64decode(cursor.encode()))
    except (ValueError, TypeError, binascii.Error):
        raise Refused("bad_request", "That cursor isn't one this computer gave.") from None
    if not isinstance(changed, int | float) or not isinstance(path, str):
        raise Refused("bad_request", "That cursor isn't one this computer gave.")
    return float(changed), path


def _answers() -> Iterator[tuple[str, _Answer]]:
    yield "files.changed", changed
    yield "files.scope", scope
    yield "files.read", read
    yield "files.search", search
    yield "files.list", list_folder


_ANSWERS: dict[str, _Answer] = dict(_answers())
