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
import hashlib
import json
import os
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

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
from atlas.devices import local_folders
from atlas.devices.devices import JsonObject, Refused
from atlas.devices.local_folders import Folder, OffLimits

# The kinds Filter 1 lets through (filter.ts's KINDS_READ).
KINDS_READ = frozenset({".pdf", ".docx", ".pptx", ".xlsx", ".xls", ".csv", ".txt", ".md"})
# A folder by one of these names is skipped whole, as is one holding .git or ending in .app.
CODE_FOLDERS = frozenset(
    {"node_modules", ".venv", "venv", "__pycache__", "dist", "build", "target"}
)
# A files.changed page holds at most this many files (files.ts's PAGE_FILES).
PAGE_FILES = 50
# A files.read answer carries at most this many bytes.
CHUNK_BYTES = 1024 * 1024
# Entries files.changed looks at in one folder, at most: past it the folder is said to be
# incomplete, never empty.
MOST_WALKED = 200_000
# Fingerprints kept, the latest used.
REMEMBERED = 1_000
# A name placed inside a folder to ask whether files there would be in reach (files.ts).
_FOLDER_PROBE = "atlas-scope.txt"


@dataclass(frozen=True)
class Root:
    """One folder Files reads, where it really is, and how it is shown: `~/Documents`."""

    folder: Folder
    real: str
    shown: str


type Place = (
    tuple[Literal["in_reach"], Folder, str]
    | tuple[Literal["switched_off"], Folder, str]
    | tuple[Literal["out_of_reach"], None, str]
)


@dataclass
class Reach:
    """The folders as they are at one ask: which are on, where each really is, and which folders
    in them Filter 1 skips (worked out once a folder)."""

    home: str
    roots: list[Root]
    on: frozenset[str]
    off_limits: OffLimits
    _skips: dict[str, bool] = field(default_factory=dict[str, bool])

    def shown(self, real: str) -> str:
        """`real` as the user sees it: from `~` under the home folder, else where it is."""
        under = os.path.relpath(real, self.home)
        if under == ".":
            return "~"
        return real if under.startswith("..") else f"~/{under}"

    def named(self, path: str) -> str:
        """Where a path the engine names (`~/…` or absolute) points, before links are followed."""
        if path == "~":
            return self.home
        if path.startswith("~/"):
            return os.path.normpath(os.path.join(self.home, path[2:]))
        if os.path.isabs(path):
            return os.path.normpath(path)
        raise Refused("bad_request", "Give a path from ~ (the home folder) or from /.")

    def root_of(self, real: str) -> Root | None:
        """The folder `real` is in, the deepest first; None outside them all."""
        within = [r for r in self.roots if real == r.real or real.startswith(r.real + os.sep)]
        return max(within, key=lambda root: len(root.real), default=None)

    def place(self, real: str) -> Place:
        """Where the file at `real` (its real path) is for Filter 1."""
        root = self.root_of(real)
        if root is None or real == root.real or self.off_limits(real):
            return ("out_of_reach", None, real)
        below = os.path.relpath(real, root.real).split(os.sep)
        if root.folder.key not in self.on:
            return ("switched_off", root.folder, real)
        if below[-1].startswith("."):
            return ("out_of_reach", None, real)
        folder = root.real
        for name in below[:-1]:
            folder = os.path.join(folder, name)
            if self.skipped(folder):
                return ("out_of_reach", None, real)
        return ("in_reach", root.folder, f"{root.shown}/{'/'.join(below)}")

    def skipped(self, folder: str) -> bool:
        """Whether Filter 1 skips the folder whole: hidden, an app, a code folder."""
        if folder not in self._skips:
            name = os.path.basename(folder)
            self._skips[folder] = (
                name.startswith(".")
                or name.lower().endswith(".app")
                or name in CODE_FOLDERS
                or os.path.lexists(os.path.join(folder, ".git"))
            )
        return self._skips[folder]

    def on_roots(self) -> list[Root]:
        return [root for root in self.roots if root.folder.key in self.on]

    def folder_names(self) -> str:
        names = [root.folder.name for root in self.on_roots()]
        return _and(names) if names else "none"


def readable(name: str) -> bool:
    """A file Filter 1 lets through, by its name: one of the kinds Atlas reads, not hidden, not
    Office's own lock file (`~$Deck.pptx`)."""
    return (
        os.path.splitext(name)[1].lower() in KINDS_READ
        and not name.startswith(".")
        and not name.startswith("~$")
    )


class Fingerprints:
    """Each file's SHA-256, worked out again only when the file changed since (by its inode, size
    and times), so a file sent a chunk at a time is read through once."""

    def __init__(self) -> None:
        self._known: dict[str, tuple[tuple[int, int, int, int], str]] = {}

    def of(self, real: str, stats: os.stat_result) -> str:
        signature = (stats.st_ino, stats.st_size, stats.st_mtime_ns, stats.st_ctime_ns)
        known = self._known.pop(real, None)
        if known is None or known[0] != signature:
            digest = hashlib.sha256()
            with open(real, "rb") as file:
                for chunk in iter(lambda: file.read(CHUNK_BYTES), b""):
                    digest.update(chunk)
            known = (signature, digest.hexdigest())
        self._known[real] = known
        if len(self._known) > REMEMBERED:
            self._known.pop(next(iter(self._known)))
        return known[1]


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


def resolve(files: EngineFiles, reach: Reach, path: str) -> str:
    """Where `path` really is, links followed, when chat may reach it: in a folder switched on,
    and not where keys and sign-ins are kept. Raises Refused otherwise."""
    named = reach.named(path)
    if reach.off_limits(named):
        raise off_limits(files)
    try:
        real = os.path.realpath(named, strict=True)
    except OSError:
        raise Refused("not_found", f"{path} isn't on {files.name}.") from None
    if reach.off_limits(real):
        raise off_limits(files)
    root = reach.root_of(real)
    if root is None:
        raise Refused(
            "bad_request",
            f"{path} isn't in the folders Atlas reads on {files.name}: {reach.folder_names()}."
            " Ask the user to move it into one of them.",
        )
    if root.folder.key not in reach.on:
        raise Refused(
            "switched_off",
            f"{root.folder.name} is switched off for Atlas on {files.name} (config.yaml's files:).",
        )
    return real


def off_limits(files: EngineFiles) -> Refused:
    return Refused(
        "off_limits",
        f"That's where {files.name} keeps keys, passwords or sign-ins, which Atlas never opens.",
    )


def read(files: EngineFiles, params: FilesReadParams) -> FilesReadResult:
    """Up to CHUNK_BYTES of a file from `offset`, checked against its fingerprint."""
    reach = files.reach()
    real = resolve(files, reach, params.path)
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


def _and(names: list[str]) -> str:
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"


def _answers() -> Iterator[tuple[str, _Answer]]:
    yield "files.changed", changed
    yield "files.scope", scope
    yield "files.read", read


_ANSWERS: dict[str, _Answer] = dict(_answers())
